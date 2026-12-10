"""An on-demand validation as both interfaces state it (plan 4g, Task 9;
design decisions 12, 17 and 20): whether one may run now and why not, the
methods on offer, and what a finished one says.

``refusal`` answers the first reason that applies, in this order: what runs
now (``conflict_refusal``, then a validation), then what the installation or
the run lacks (the mode, the pipeline, the reads), then what one organism
lacks (``target``). ``conflict_refusal`` alone is the question a validation
asks again once it holds the validation lock: an analysis takes its own lock
and then reads the validation lock, so whichever came first, one of the two
sees the other (``core/workflow/run_lock.py``).

Where Validate is offered at all is the Organisms view's ``can_validate``;
``resolve_target`` finds the organism a request names in that view.

Every sentence can be read from another computer, so none names a path.
Plain functions; no pydantic and nothing from ``api/`` (Dash imports this).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple, Union

from nanometa_live.app.utils.outdir_resolution import (
    resolve_outdir_for_fingerprint)
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_taxids_are_ncbi)
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.watchlist.watchlist_manager import (
    get_watchlist_manager)
from nanometa_live.core.workflow.bundle_import_marker import import_running
from nanometa_live.core.workflow.confirmation_settings import (
    changed_settings)
from nanometa_live.core.workflow.on_demand_genomes import (
    genome_of, offline_sentence)
from nanometa_live.core.workflow.on_demand_helpers import validation_minimum
from nanometa_live.core.workflow.on_demand_validator import NO_PIPELINE
from nanometa_live.core.workflow.run_lock import (
    analysis_lock_held, read_orphan_run)
from nanometa_live.core.workflow.validation_lock import (
    VALIDATION_RUNNING, running_sentence, running_validation)
from nanometa_live.core.workflow.validation_models import (
    ResultLine, ValidationOutcome, ValidationTarget)
from nanometa_live.viewmodels.preparation import offline_mode
from nanometa_live.viewmodels.preparation_genomes import cache_dir_of
from nanometa_live.viewmodels.preparation_texts import (
    analysis_active, analysis_starting)
from nanometa_live.viewmodels.run_control import (
    ORPHAN_TITLE, VALIDATION_RUNNING_TITLE)
from nanometa_live.viewmodels.validation import STATUS_WORDS
from nanometa_live.viewmodels.validation_texts import NOT_MEASURED

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #

#: The codes of ``refusal``, in the order they are asked.
REFUSAL_CODES = (
    "starting", "running", "orphan", "lock_unread", "import_running", "busy",
    "visualization_only", "no_pipeline", "no_reads", "invalid",
    "offline_genome")

TITLES = {
    "starting": "Analysis starting",
    "running": "Analysis running",
    "orphan": ORPHAN_TITLE,
    "lock_unread": "Run lock not readable",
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
    "lock_unread": ("Whether an analysis is writing these results could not "
                    "be read: the results folder's run lock cannot be "
                    "opened. Nothing is validated until it can."),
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
SHARED_NODE = (
    "Several watched organisms are counted under this number in {sample}: "
    "{names}. To choose one, press Validate on its card.")
ENTRY_NOT_COUNTED = (
    "The watched organism asked for is not counted under this number in "
    "{sample}; open the dialog again from its card.")
ALL_SAMPLES_WORDS = "all samples together"
VIEW_UNREAD = "The organisms of these results could not be read; try again."
UNEXPECTED_TITLE = "Not started"
UNEXPECTED = "The validation could not be started ({kind})."
READ_FAILED = "Whether a validation is possible could not be read ({kind})."

#: Beside a validation that can start (``settings_note``).
SETTINGS_OF_THE_RUN = (
    "This validation uses the settings the run was made with, not the present "
    "ones: {changes}.")

#: The outcome of a cancelled validation; named, because it is also stated
#: in the dialog of another organism and outside the dialog.
CANCELLED = "The validation of {name} was cancelled."
#: The outcome of one that ended on an unexpected error.
ENDED_UNEXPECTEDLY = "The validation failed ({kind}; see the log)."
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


def stored_genome(config: Mapping[str, Any], target: ValidationTarget, *,
                  taxids_are_ncbi: Optional[bool] = None) -> Optional[Path]:
    """The genome a validation of ``target`` would use, or None.
    ``taxids_are_ncbi`` is this process's loaded database's when not given:
    a background worker has none loaded and gives it."""
    if taxids_are_ncbi is None:
        taxids_are_ncbi = loaded_database_taxids_are_ncbi()
    return genome_of(target, Path(cache_dir_of(config)) / "genomes",
                     taxids_are_ncbi=taxids_are_ncbi)


def genome_stamp(config: Mapping[str, Any], target: ValidationTarget, *,
                 taxids_are_ncbi: Optional[bool] = None
                 ) -> Optional[Tuple[Path, int, int, int]]:
    """The version of the genome ``target`` has in the cache, or None."""
    try:
        path = stored_genome(config, target, taxids_are_ncbi=taxids_are_ncbi)
        if path is None:
            return None
        stat = path.stat()
        return path, stat.st_mtime_ns, stat.st_size, stat.st_ino
    except OSError:
        return None


def conflict_refusal(config: Mapping[str, Any],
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
    try:
        if analysis_lock_held(results_dir):
            return _refused("running")
    except OSError as exc:
        logger.warning("The run lock could not be read: %s", exc)
        return _refused("lock_unread")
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
    if not offline_mode(config) or stored_genome(config, target) is not None:
        return None
    return _refused("offline_genome", offline_sentence(
        target, Path(cache_dir_of(config)) / "genomes",
        taxids_are_ncbi=loaded_database_taxids_are_ncbi()))


def _busy(config: Mapping[str, Any], own: Optional[str]
          ) -> Tuple[Optional[str], Optional[str]]:
    """The organism a validation runs for and the sentence about it."""
    if own:
        return own, VALIDATION_RUNNING.format(organism=own)
    running = running_validation(_data_dir(config))
    if running is None:
        return None, None
    return running.organism, running_sentence(running)


def refusal(config: Optional[Mapping[str, Any]],
            status: Optional[Mapping[str, Any]], *,
            target: Optional[ValidationTarget],
            own: Optional[str] = None) -> Optional[RunRefusal]:
    """Why a validation may not run now, or None (see the module docstring
    for the order). Without a ``target`` no organism is asked about.
    ``own`` is the organism of a validation the caller has started and that
    may not hold the validation lock yet."""
    config = config or {}
    return _refusal(config, status, target, _busy(config, own)[1])


def _refusal(config: Mapping[str, Any], status: Optional[Mapping[str, Any]],
             target: Optional[ValidationTarget],
             busy: Optional[str]) -> Optional[RunRefusal]:
    refused = conflict_refusal(config, status)
    if refused is not None:
        return refused
    if busy:
        return _refused("busy", busy)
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
# The organism asked for
# --------------------------------------------------------------------------- #

def _entry_of(manager_key: Optional[int]) -> Optional[Dict[str, Any]]:
    """The live watchlist's entry a watched card is, as a mapping."""
    if manager_key is None:
        return None
    return next((e for e in get_watchlist_manager()
                 .get_entries_with_toggle_state()
                 if e["manager_key"] == manager_key), None)


def resolve_target(view, config: Mapping[str, Any], taxid: int, *,
                   sample: Optional[str], method: str,
                   entry_id: Optional[str] = None
                   ) -> Union[ValidationTarget, RunRefusal]:
    """The organism a request names, or why it is refused.

    ``view`` is the Organisms view of ``sample`` (None: all samples) and
    ``taxid`` the number the organism's reads are counted under there.
    ``entry_id`` (``WatchedRow.entry_id``) is the watched card pressed. Two
    watched organisms can be counted under one database node, and the entry
    decides the genome and the name in every sentence, so without it such a
    number is refused, never given to the first. Reads the live watchlist:
    for the application's own process, not a background worker.
    """
    if view.state == "error":       # its message can carry a path
        return RunRefusal("unexpected", UNEXPECTED_TITLE, VIEW_UNREAD)
    if view.state != "ok":
        return _refused("invalid", view.message)
    where = sample or ALL_SAMPLES_WORDS
    cards = [c for c in view.watched if c.detected and c.counted_taxid == taxid]
    if entry_id is not None:
        cards = [c for c in cards if c.entry_id == entry_id]
        if not cards:
            return _refused("invalid", ENTRY_NOT_COUNTED.format(sample=where))
    elif len(cards) > 1:
        return _refused("invalid", SHARED_NODE.format(
            sample=where, names=", ".join(c.name for c in cards)))
    if cards and cards[0].can_validate:
        return ValidationTarget(taxid, cards[0].name, method, sample,
                                _entry_of(cards[0].entry_key))
    for row in () if cards else view.rows:
        if row.can_validate and not row.watched and row.taxid == taxid:
            return ValidationTarget(taxid, row.name, method, sample)
    return _refused("invalid", not_offered_sentence(config, sample))


# --------------------------------------------------------------------------- #
# The offer
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class MethodChoice:
    value: str
    label: str
    detail: str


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
    ``running`` is the organism of the one that runs. ``recheck``: the reason
    ends without an event, so whoever shows it has to ask again. ``note`` is
    about a validation that is possible: the settings it uses, when they are
    not the present ones."""
    available: bool
    reason: Optional[str]
    methods: Tuple[MethodChoice, ...]
    running: Optional[str]
    recheck: bool
    note: Optional[str] = None


def _setting_text(value: Any) -> str:
    return ("on" if value else "off") if isinstance(value, bool) else (
        f"{value:g}" if isinstance(value, float) else str(value))


def settings_note(config: Mapping[str, Any]) -> Optional[str]:
    """That a validation uses the confirmation settings of the run, when the
    configuration now holds others; None when they agree or the run recorded
    none."""
    changed = changed_settings(resolve_outdir_for_fingerprint(config), config)
    if not changed:
        return None
    return SETTINGS_OF_THE_RUN.format(changes=", ".join(
        f"{label} {_setting_text(then)} (now {_setting_text(now)})"
        for label, then, now in changed))


def _ends_unannounced(refused: Optional[RunRefusal],
                      status: Optional[Mapping[str, Any]],
                      own: Optional[str]) -> bool:
    """Whether the refusal comes from a lock, which another process can hold:
    its release is announced by no event. This application's own analysis and
    validation announce their end."""
    if refused is None:
        return False
    if refused.code == "running":
        return not analysis_active(status)
    return (refused.code in ("orphan", "lock_unread", "import_running")
            or (refused.code == "busy" and own is None))


def gather_on_demand(config: Optional[Mapping[str, Any]],
                     status: Optional[Mapping[str, Any]], *,
                     own: Optional[str] = None) -> OnDemandOffer:
    """``own`` as in ``refusal``. What runs is read once, so the reason and
    ``running`` describe one moment."""
    config = config or {}
    running, busy = _busy(config, own)
    refused = _refusal(config, status, None, busy)
    return OnDemandOffer(
        available=refused is None,
        reason=refused.sentence if refused else None, methods=METHODS,
        running=running, recheck=_ends_unannounced(refused, status, own),
        note=settings_note(config) if refused is None else None)


def unread_offer(exc: BaseException) -> OnDemandOffer:
    """The offer when it could not be read; ``exc`` is named by its type. No
    event says that it can be read again."""
    return OnDemandOffer(False, READ_FAILED.format(kind=type(exc).__name__),
                         METHODS, None, True)


# --------------------------------------------------------------------------- #
# The outcome
# --------------------------------------------------------------------------- #

METHOD_NAMES = {"blast": "BLAST", "minimap2": "minimap2",
                "both": "BLAST and minimap2"}
#: The failed checks named in a sentence; the rest are counted.
FAILED_NAMED = 6

NO_RESULT = "The validation finished and gave no result for {name}."
NO_RESULT_IN_SAMPLE = "The validation gave no result for {name} in {sample}."
METHOD_WITHOUT_RESULT = "{method} gave no result."
METHOD_WITHOUT_RESULT_IN_SAMPLE = (
    "{method} gave no result for {name} in {sample}.")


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


def failed_parts_sentence(outcome: ValidationOutcome,
                          sample: Optional[str]) -> str:
    """The checks of a validation that failed while others gave a result, or
    "". Those of the sample in view are named first, so the count that ends
    a long list never stands for them."""
    if not outcome.failed:
        return ""
    parts = sorted(outcome.failed, key=lambda part: part.sample != sample)
    named = ", ".join(
        f"{part.sample} ({METHOD_NAMES.get(part.method, part.method)})"
        for part in parts[:FAILED_NAMED])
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


def _silent_methods(outcome: ValidationOutcome, sample: str) -> List[str]:
    """The methods asked for that gave neither a result nor a failure of
    ``sample``."""
    seen = {r.method for r in outcome.results if r.sample == sample}
    seen |= {part.method for part in outcome.failed if part.sample == sample}
    if "both" in seen:
        return []
    asked: Iterable[str] = (("blast", "minimap2") if outcome.method == "both"
                            else (outcome.method,))
    return [method for method in asked if method not in seen]


def _without_result(outcome: ValidationOutcome, stated: str,
                    sample: Optional[str]) -> Tuple[str, str]:
    """What gave no result and no failure: of the sample in view when
    another one's result is stated, and of the sample stated."""
    in_view = ""
    if sample and sample != stated:
        silent = _silent_methods(outcome, sample)
        if len(silent) == (2 if outcome.method == "both" else 1):
            in_view = NO_RESULT_IN_SAMPLE.format(name=outcome.name,
                                                 sample=sample)
        elif silent:
            in_view = METHOD_WITHOUT_RESULT_IN_SAMPLE.format(
                method=METHOD_NAMES[silent[0]], name=outcome.name,
                sample=sample)
    silent = _silent_methods(outcome, stated)
    return in_view, (METHOD_WITHOUT_RESULT.format(
        method=METHOD_NAMES[silent[0]]) if silent else "")


def outcome_words(outcome: ValidationOutcome,
                  sample: Optional[str]) -> OutcomeWords:
    """The sentence of a finished validation for the sample in view (None:
    all samples). A sample in view or a method asked for that gave no result
    is said to have none, and a check that failed is named, beside the
    result that is stated."""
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
    failed = failed_parts_sentence(outcome, sample)
    in_view, silent = _without_result(outcome, stated.sample, sample)
    confirmed = all(line.status == "confirmed" for line in lines)
    return OutcomeWords(
        " ".join(filter(None, (in_view, text, silent, failed))),
        "info" if confirmed and not (failed or in_view or silent)
        else "warning",
        stated.sample, outcome.method if len(lines) > 1 else stated.method)
