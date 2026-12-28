"""On-demand validation of one organism of a finished run.

The engine behind the Validate control of both interfaces (plan 4g). It runs
nanometanf's ``--validation_only`` entry over the run's own results folder:

1. the organism's genome is looked up, and fetched when it is missing
   (``on_demand_genomes``; the preparation lock is held for the fetch only);
2. the launch is handed this organism's genome alone, a copy of the run's
   validation aggregate whose other organisms nanometanf carries over
   (``pathogen_genomes_store``), and the confirmation settings the run was
   made with (``confirmation_settings``);
3. Nextflow runs with ``-resume`` in the main run's launch and work folder,
   as a child process that a cancel ends with everything it started;
4. the results the pipeline published into ``<results>/validation/`` are read
   back, without those of a check that failed in this launch
   (``on_demand_failures``). This module keeps no figures of its own: the
   record it adds (``on_demand_helpers.record_check``) says only that the
   check was made.

The caller holds the installation's validation lock (``validation_lock``)
for the whole call. ``validate`` returns a ``ValidationOutcome``, or raises
``ValidationCancelled`` or ``ValidationFailed``, whose sentence names no path.
A launch that failed also writes ``<results>/logs/on_demand_validation_*.log``;
a cancel is not a failure and writes none.
"""

import logging
import subprocess
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from nanometa_live.core.taxonomy.database_profile import load_profile_for_db
from nanometa_live.core.utils.loader_utils import _is_file_settled
from nanometa_live.core.workflow import pathogen_genomes_store
from nanometa_live.core.workflow.bundle_children import (
    BundleCancelled, run_child)
from nanometa_live.core.workflow.confirmation_settings import (
    write_params_file)
from nanometa_live.core.workflow.nextflow_manager import (
    NextflowManager,
    parse_pipeline_source,
)
from nanometa_live.core.workflow.on_demand_failures import (
    failed_checks, marker_stamps)
from nanometa_live.core.workflow.on_demand_genomes import (
    fetch_genome, genome_of, offline_sentence)
from nanometa_live.core.workflow.on_demand_helpers import (
    _validation_timeout_seconds,
    record_check,
    resolve_launch_context,
    resource_ceiling_args,
    write_failure_log,
)
from nanometa_live.core.workflow.validation_lock import HeldValidation
from nanometa_live.core.workflow.validation_models import (
    FailedPart,
    ResultLine,
    ValidationCancelled,
    ValidationFailed,
    ValidationOutcome,
    ValidationTarget,
)

__all__ = [
    "FailedPart",
    "OnDemandValidator",
    "ResultLine",
    "ValidationCancelled",
    "ValidationFailed",
    "ValidationOutcome",
    "ValidationTarget",
]

logger = logging.getLogger(__name__)

PREPARING = "Preparing the validation..."
FETCHING = "Fetching the reference genome of {name}..."
RUNNING = "Running the pipeline..."
READING = "Reading the results..."

NO_PIPELINE = (
    "Validation runs the nanometanf pipeline, and no pipeline source is set. "
    "Set it on the Configuration page and try again.")
NO_READS = (
    "The reads of this run were not found: it kept no classified reads, and "
    "the folder with the original reads is not set or cannot be read.")
NOT_WRITTEN = (
    "The validation could not be prepared: a file could not be written. "
    "Check the free disk space and the log of the application.")
#: Added to the sentence of a failure whose log was written.
_SEE_LOG = " The log is in the logs folder of the results."
NO_ENVIRONMENT = (
    "The pipeline could not be started: its environment is not complete.")
NO_NEXTFLOW = "Nextflow was not found on this machine."
NOT_STARTED = "The pipeline could not be started."
PIPELINE_FAILED = "The pipeline run for {name} failed."
CHECK_FAILED = (
    "The pipeline ran, and the check itself failed for {name}, so there is "
    "no new result.")
TIMED_OUT = (
    "The validation of {name} did not finish within {minutes} minutes and "
    "was stopped. A longer limit is set with validation_timeout_minutes.")
UNREADABLE = (
    "The validation finished, and its results could not be read ({error}).")

#: How long the results are waited for while the pipeline's newest files are
#: inside the readers' stability window.
_SETTLE_S = 5.0


class _Stop:
    """What ends the pipeline: a cancel, or the time limit.

    Both go to ``run_child`` as its cancel, because a cancel ends the process
    group with SIGTERM and SIGKILL after a grace period, while the timeout of
    ``run_child`` sends SIGKILL at once, which leaves Nextflow no time to end
    its tasks and containers.
    """

    def __init__(self, cancelled: Callable[[], bool], seconds: float) -> None:
        self._cancelled = cancelled
        self._deadline = time.monotonic() + seconds
        self.timed_out = False

    def __call__(self) -> bool:
        if self._cancelled():
            return True
        self.timed_out = time.monotonic() >= self._deadline
        return self.timed_out


class OnDemandValidator:
    """Validates one organism against its genome in one results folder."""

    def __init__(
        self,
        results_dir: str,
        input_dir: Optional[str] = None,
        cache_dir: Optional[str] = None,
        genome_manager: Optional[Any] = None,
        taxids_are_ncbi: Optional[bool] = None,
    ):
        """
        Args:
            results_dir: The run's results folder.
            input_dir: The folder with the original reads; needed only when
                the run kept no classified reads.
            cache_dir: The genome cache (``genome_cache_dir``); the data
                folder when not given.
            genome_manager: The manager to fetch a missing genome with; the
                shared one when not given.
            taxids_are_ncbi: The loaded database's profile flag. None reads
                it from the database's files, as a background worker must:
                the process-wide profile is empty there.
        """
        self.results_dir = Path(results_dir)
        self.input_dir = Path(input_dir) if input_dir else None

        # genomes/ and blast/ are shared by every analysis of the
        # installation, so they follow the data folder (--data-dir), not
        # a hardcoded ~/.nanometa.
        if cache_dir:
            self.cache_dir = Path(cache_dir)
        else:
            from nanometa_live.core.utils.paths import get_data_dir_from_env
            self.cache_dir = Path(get_data_dir_from_env())
        self.genomes_dir = self.cache_dir / "genomes"
        self.blast_dir = self.cache_dir / "blast"
        self.genomes_dir.mkdir(parents=True, exist_ok=True)
        self.blast_dir.mkdir(parents=True, exist_ok=True)

        self.validation_dir = self.results_dir / "on_demand_validation"
        self.validation_dir.mkdir(parents=True, exist_ok=True)

        self._genome_manager = genome_manager
        self._taxids_are_ncbi = taxids_are_ncbi

    def validate(
        self,
        target: ValidationTarget,
        config: Dict[str, Any],
        *,
        held: HeldValidation,
        cancelled: Callable[[], bool],
        say: Callable[[str], None],
    ) -> ValidationOutcome:
        """Validate ``target`` in every sample of the results folder.

        ``held`` is the validation lock the caller holds: the pipeline's
        process id is recorded in it. ``cancelled`` is asked between the
        steps and twice a second while the pipeline runs; a genome fetch in
        progress finishes first. ``say`` is given one line per step.
        """
        say(PREPARING)
        source = config.get("pipeline_source")
        if not source:
            raise ValidationFailed(NO_PIPELINE)
        reads_dir = self._reads_dir()
        _stop_if(cancelled)
        genome = self._genome(target, config, held, cancelled, say)
        _stop_if(cancelled)

        context = resolve_launch_context(config)
        if context is None:
            raise ValidationFailed(NOT_WRITTEN)
        try:
            list_path, genomes = pathogen_genomes_store.write_launch_list(
                self.validation_dir, target.taxid, genome)
            previous = pathogen_genomes_store.write_previous_aggregate(
                self.results_dir, self.validation_dir)
            params_file = write_params_file(
                self.validation_dir, str(self.results_dir), config)
        except OSError as exc:
            logger.error("The genome list or the settings of the validation "
                         "could not be written: %s", exc)
            raise ValidationFailed(NOT_WRITTEN) from None
        launch_dir, work_dir = context
        cmd = self._command(source, config, target.method, work_dir=work_dir,
                            reads_dir=reads_dir, genome_list=list_path,
                            taxids=sorted(genomes, key=int),
                            params_file=params_file,
                            previous_aggregate=previous)
        before = marker_stamps(self.results_dir)
        say(RUNNING)
        self._run(cmd, launch_dir, target, config, held, cancelled)
        say(READING)
        failed, details = failed_checks(self.results_dir, target.taxid, before)
        outcome = self._outcome(target, failed)
        if outcome.results:
            record_check(self.results_dir, target, failed)
        elif failed:
            raise self._failed(cmd, launch_dir,
                               CHECK_FAILED.format(name=target.name), details)
        return outcome

    def _failed(self, cmd: List[str], launch_dir: Path, sentence: str,
                detail: str) -> ValidationFailed:
        """The failure of a launch, with its log written."""
        written = write_failure_log(self.results_dir, cmd, launch_dir, detail)
        return ValidationFailed(sentence + (_SEE_LOG if written else ""))

    def _reads_dir(self) -> Path:
        """The folder named as ``--reads_dir``.

        The pipeline takes the classified reads of the Kraken2 folder when
        there are any and then reads nothing from this one, which must still
        exist: the Kraken2 folder itself is named then, so a run can be
        checked with its input drive detached. Without them the original
        reads are needed. The results folder holds no reads and is never
        named: the pipeline would find nothing and validate nothing.
        """
        kraken2 = self.results_dir / "kraken2"
        if any(kraken2.glob("*.kraken2.classified.fastq.gz")):
            return kraken2
        if self.input_dir is None or not self.input_dir.is_dir():
            raise ValidationFailed(NO_READS)
        return self.input_dir

    def _genome(self, target: ValidationTarget, config: Dict[str, Any],
                held: HeldValidation, cancelled: Callable[[], bool],
                say: Callable[[str], None]) -> Path:
        """The organism's genome file, fetched when it is missing."""
        ncbi = self._taxids_are_ncbi
        if ncbi is None:
            ncbi = load_profile_for_db(
                config.get("kraken_db") or "").taxids_are_ncbi
        genome = genome_of(target, self.genomes_dir, taxids_are_ncbi=ncbi)
        if genome is not None:
            return genome
        manager = None
        if not config.get("offline_mode"):
            manager = self._genome_manager or self._shared_manager()
        if manager is None or manager.offline_mode:
            raise ValidationFailed(offline_sentence(
                target, self.genomes_dir, taxids_are_ncbi=ncbi))
        from nanometa_live.core.utils.paths import NanometaPaths
        say(FETCHING.format(name=target.name))
        try:
            return fetch_genome(
                target, manager, taxids_are_ncbi=ncbi,
                data_dir=Path(NanometaPaths.from_config(config).data_dir),
                holder=held.holder)
        except ValidationFailed:
            _stop_if(cancelled)   # a cancel asked for meanwhile comes first
            raise

    def _shared_manager(self) -> Any:
        """The application's genome manager, which carries its offline mode;
        one made here would fetch whatever the switch says."""
        from nanometa_live.core.utils.genome_manager import get_genome_manager
        return get_genome_manager(cache_dir=str(self.cache_dir))

    def _command(self, source: str, config: Dict[str, Any], method: str, *,
                 work_dir: Path, reads_dir: Path, genome_list: Path,
                 taxids: List[str], params_file: Path,
                 previous_aggregate: Optional[Path] = None) -> List[str]:
        """The Nextflow command.

        Only the organism asked for is named. The pipeline rebuilds its
        aggregate over the organisms it checks and carries every other
        organism's entry over from ``previous_aggregate``, the copy of the
        run's aggregate (None when the run has none). ``params_file`` gives the
        validation tasks the settings of the run, whatever the configuration
        says now, so ``-resume`` serves a repeated check of the same organism
        from the work folder.
        """
        # "remote:dev" is a configuration value, not a project name.
        project, revision = parse_pipeline_source(source)
        cmd = ["nextflow", "run", project]
        if revision:
            cmd += ["-r", revision]
        cmd += [
            "-resume",
            "-work-dir", str(work_dir),
            "-params-file", str(params_file),
            "--validation_only",
            "--kraken2_output_dir", str(self.results_dir / "kraken2"),
            "--reads_dir", str(reads_dir),
            "--run_validation",
            "--validation_method", method,
            "--pathogen_genomes", str(genome_list),
            "--taxids_to_validate", ",".join(taxids),
            "--outdir", str(self.results_dir),
        ]
        if previous_aggregate is not None:
            cmd += ["--validation_previous_aggregate", str(previous_aggregate)]
        cmd += [
            "-profile", config.get("pipeline_profile", "conda"),
        ]
        return cmd + resource_ceiling_args(config)

    def _run(self, cmd: List[str], launch_dir: Path, target: ValidationTarget,
             config: Dict[str, Any], held: HeldValidation,
             cancelled: Callable[[], bool]) -> None:
        """Run the pipeline to a successful end, or raise."""
        def failed(sentence: str, detail: str) -> ValidationFailed:
            return self._failed(cmd, launch_dir, sentence, detail)

        try:
            # Every offline guarantee of a pipeline run is in this
            # environment; it refuses when a configured cache is missing.
            env = NextflowManager._build_nextflow_env(config)
        except (RuntimeError, OSError) as exc:
            raise failed(NO_ENVIRONMENT,
                         f"environment setup failed: {exc}\n") from None

        seconds = _validation_timeout_seconds(config)
        stop = _Stop(cancelled, seconds)
        logger.info("Running on-demand validation: %s", " ".join(cmd))
        try:
            # The limit itself is _Stop's; this one only bounds run_child.
            done = run_child(cmd, timeout=seconds + 3600, cancelled=stop,
                             on_start=held.started_child, capture_output=True,
                             text=True, env=env, cwd=str(launch_dir))
        except BundleCancelled:
            if not stop.timed_out:
                raise ValidationCancelled() from None
            minutes = max(1, round(seconds / 60))
            raise failed(
                TIMED_OUT.format(name=target.name, minutes=minutes),
                f"stopped at the time limit of {seconds} seconds\n") from None
        except FileNotFoundError as exc:
            raise failed(
                NO_NEXTFLOW,
                f"launch failed (nextflow not found in PATH?): {exc}\n"
                f"PATH: {env.get('PATH', '')}\n") from None
        except (OSError, ValueError, subprocess.SubprocessError):
            logger.exception("The on-demand validation could not be started")
            raise failed(NOT_STARTED, "unexpected error:\n"
                         + traceback.format_exc()) from None
        if done.returncode != 0:
            if cancelled():   # it ended by itself while being asked to
                raise ValidationCancelled()
            logger.error("The on-demand validation failed: %s", done.stderr)
            raise failed(
                PIPELINE_FAILED.format(name=target.name),
                f"exit code: {done.returncode}\n"
                f"--- stdout ---\n{done.stdout or ''}\n"
                f"--- stderr ---\n{done.stderr or ''}\n")

    def _outcome(self, target: ValidationTarget,
                 failed: Tuple[FailedPart, ...]) -> ValidationOutcome:
        """What the pipeline published for the organism, every sample, but
        for the checks in ``failed``: their files are an earlier check's."""
        from nanometa_live.core.parsers.blast_validation_parser import (
            ValidationParser)
        self._let_files_settle(target.taxid)
        try:
            found = ValidationParser(
                str(self.results_dir)).get_validation_results(taxid=target.taxid)
        except Exception as exc:
            logger.exception("The results of the on-demand validation could "
                             "not be read")
            raise ValidationFailed(
                UNREADABLE.format(error=type(exc).__name__)) from None
        wanted = {"blast": ("blast", "both"), "minimap2": ("minimap2", "both"),
                  "both": ("blast", "minimap2", "both")}[target.method]
        stale = {(part.sample, method) for part in failed
                 for method in (part.method, "both")}
        lines = [
            ResultLine(
                sample=r.sample_id, method=r.validation_method,
                status=r.status_display, validated=int(r.validated_reads),
                total=int(r.total_reads) or None,
                identity=float(r.percent_identity_mean) or None)
            for r in found if r.validation_method in wanted
            and (r.sample_id, r.validation_method) not in stale]
        lines.sort(key=lambda line: (line.sample, line.method))
        return ValidationOutcome(target.taxid, target.name, target.method,
                                 tuple(lines), failed)

    def _let_files_settle(self, taxid: int) -> None:
        """Wait out the stability window of the organism's newest hit files.

        A reader skips a file written within the last second, because it may
        be half-written. These are as old as the pipeline's exit and are
        whole, and the outcome is read once.
        """
        folder = self.results_dir / "validation" / "blast"
        deadline = time.monotonic() + _SETTLE_S
        while time.monotonic() < deadline and not all(
                _is_file_settled(str(path))
                for path in folder.glob(f"*_taxid{taxid}.blast.tsv")):
            time.sleep(0.2)


def _stop_if(cancelled: Callable[[], bool]) -> None:
    if cancelled():
        raise ValidationCancelled()
