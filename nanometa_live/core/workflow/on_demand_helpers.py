"""Helpers for on-demand validation.

Split out of ``on_demand_validator`` so that module carries the workflow --
the same split used for ``*_tab.py`` / ``*_helpers.py`` elsewhere in the
codebase. Also here: on which organisms a validation is offered, and the
record of the checks that were made.
"""

import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.workflow.acknowledgements import single_line
from nanometa_live.core.workflow.validation_models import (
    FailedPart, ValidationTarget)

logger = logging.getLogger(__name__)

# Default on-demand validation timeout (minutes) when config does not set one.
_DEFAULT_VALIDATION_TIMEOUT_MINUTES = 30


def _is_int_str(value: Any) -> bool:
    """True if ``value`` is a string (or value) that parses as an int."""
    try:
        int(value)
        return True
    except (TypeError, ValueError):
        return False


def _normalise_sample_filter(sample: Optional[str]) -> Optional[str]:
    """Map the GUI's aggregate-scope tokens to "no sample filter".

    The Organisms tab passes ``sample="all"`` (and older callers "All
    Samples") when a validation is requested at aggregate scope. Forwarding
    that token into ``ValidationParser.get_validation_results(sample=...)``
    treats it as a literal sample name that matches nothing, so a successful
    validation run was reported to the operator as "did not return a result"
    (2026-08-18). ``None`` means "all samples" to the parser.
    """
    if not sample:
        return None
    if sample.strip().lower() in ("all", "all samples"):
        return None
    return sample


def resolve_launch_context(
    config: Optional[Dict[str, Any]],
) -> Optional[Tuple[Path, Path]]:
    """Return ``(launch_dir, work_dir)`` for an on-demand Nextflow launch.

    ``-resume`` resolves through the run history in
    ``<launch dir>/.nextflow/history`` and the task cache under
    ``-work-dir``, so BOTH must match the main pipeline's launch
    (``NextflowManager``: cwd=data_dir, -work-dir <data_dir>/work). Sharing
    only the outdir shares nothing -resume reads; without these two
    Nextflow printed "It appears you have never run this project before --
    Option `-resume` is ignored" and re-ran every previously-validated pair
    from scratch (2026-08-18). Returns ``None`` when the work dir cannot be
    created.
    """
    from nanometa_live.core.utils.paths import NanometaPaths
    launch_dir = Path(NanometaPaths.from_config(config or {}).data_dir)
    work_dir = launch_dir / "work"
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.error(f"Cannot create Nextflow work dir {work_dir}: {e}")
        return None
    return launch_dir, work_dir


def write_failure_log(
    results_dir: Path, cmd: List[str], launch_dir: Path, detail: str
) -> bool:
    """Persist a failed launch's full context to ``<results>/logs/``.

    The GUI error message tells the operator to check that directory --
    this makes it true. The launcher runs in a DiskcacheManager background
    worker whose logger output reaches no file the operator (or a debugger)
    can find, so without this file a failed launch is undiagnosable: the
    2026-08-18 release check burned an hour on exactly that. Best effort by
    design; never raises. Returns whether the file was written, so a sentence
    does not point at one that is not there.
    """
    try:
        log_dir = results_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = log_dir / f"on_demand_validation_{stamp}.log"
        log_path.write_text(
            f"command: {' '.join(cmd)}\n"
            f"cwd: {launch_dir}\n"
            f"{detail}"
        )
        logger.error(f"Launch details written to {log_path}")
        return True
    except OSError as write_err:
        logger.warning(f"Could not write on-demand failure log: {write_err}")
        return False


def _genome_file_looks_valid(path: Path) -> bool:
    """Cheap sanity check that ``path`` is a non-empty FASTA file.

    has_genome() only tests existence; a zero-byte or truncated download
    passes it but fails opaquely once Nextflow tries to align against it.
    """
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return False
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            first = fh.readline().lstrip()
        return first.startswith(">")
    except OSError:
        return False


def resource_ceiling_args(config: Optional[Dict[str, Any]]) -> List[str]:
    """``--max_cpus`` / ``--max_memory`` for the on-demand command line.

    Resolved by ``parameter_mapping.resource_ceiling_params``, the resolver
    the main launch uses, so both runs are clamped to the same machine.
    Without them BLAST and minimap2 requested ``8.GB * attempt`` under the
    pipeline's 16 GB default ceiling and an 8 GB laptop aborted where the
    main run had been clamped (audit 2026-11-06, finding 32).
    """
    from nanometa_live.core.config.parameter_mapping import resource_ceiling_params
    args: List[str] = []
    for key, value in resource_ceiling_params(config or {}).items():
        args.extend([f"--{key}", str(value)])
    return args


def _validation_timeout_seconds(config: Optional[Dict[str, Any]]) -> int:
    """How long the pipeline may run, from ``validation_timeout_minutes``
    (default 30 minutes, at least 60 s)."""
    minutes = (config or {}).get(
        "validation_timeout_minutes", _DEFAULT_VALIDATION_TIMEOUT_MINUTES
    )
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        minutes = _DEFAULT_VALIDATION_TIMEOUT_MINUTES
    return max(60, int(minutes * 60))


# --------------------------------------------------------------------------- #
# Where a validation is offered
# --------------------------------------------------------------------------- #

def validation_minimum(config: Optional[Mapping[str, Any]]) -> Optional[int]:
    """The reads an organism needs before Validate is offered, or None when
    confirmation testing is off and it is offered for none."""
    config = config or {}
    if not config.get("blast_validation", False):
        return None
    from nanometa_live.core.config.config_loader import default_config
    return int(config.get("min_reads_for_validation")
               or default_config()["min_reads_for_validation"])


def validation_offered(minimum: Optional[int], reads: int, *, rank: str,
                       watched: bool) -> bool:
    """Whether an organism with ``reads`` is one Validate is offered for.

    ``minimum`` is ``validation_minimum``'s. A watched organism is offered at
    any rank the watchlist matches, subspecies included; another one as a
    species only. This says nothing about what is possible right now (a run
    in progress, no pipeline source).
    """
    return (minimum is not None and reads >= minimum
            and (watched or rank == "S"))


# --------------------------------------------------------------------------- #
# The record of the checks made on demand
# --------------------------------------------------------------------------- #

#: The file in ``<results>/on_demand_validation/``. It holds no figures: the
#: results of a check are the files the pipeline published.
CHECKS_FILE = "checks.tsv"
_CHECKS_HEADER = "time\torganism\ttaxid\tmethod"
_METHODS_OF = {"blast": ("blast",), "minimap2": ("minimap2",),
               "both": ("blast", "minimap2")}

#: Folders whose parsed record is kept.
_MEMO_MAX = 8


@dataclass(frozen=True)
class CheckRecord:
    """A check made on demand: when, of which organism (``taxid`` is the one
    its reads are counted under) and by ``method`` ("blast", "minimap2" or
    "both")."""
    time: datetime
    organism: str
    taxid: int
    method: str

    @property
    def methods(self) -> Tuple[str, ...]:
        return _METHODS_OF[self.method]


NO_CHECKS: Mapping[int, CheckRecord] = MappingProxyType({})

_checks_memo: "OrderedDict[str, tuple]" = OrderedDict()
_checks_lock = threading.Lock()


def clear_checks_memo() -> None:
    """Empty the memo of parsed records (both reset paths call this)."""
    with _checks_lock:
        _checks_memo.clear()


def record_check(results_dir: Path, target: ValidationTarget,
                 failed: Sequence[FailedPart] = ()) -> None:
    """Record that ``target`` was checked now. Never raises: a record that
    cannot be written is logged, and the validation stands.

    A method that failed for a sample (``failed``) is left out: that sample
    still shows an earlier check, which must not carry this one's time.
    """
    done = [m for m in _METHODS_OF[target.method]
            if m not in {part.method for part in failed}]
    if not done:
        return
    method = target.method if len(done) > 1 else done[0]
    line = "\t".join((datetime.now().astimezone().isoformat(),
                      single_line(target.name), str(int(target.taxid)), method))
    try:
        with open(Path(results_dir) / "on_demand_validation" / CHECKS_FILE,
                  "a+b") as fh:
            end = fh.seek(0, os.SEEK_END)
            before = _CHECKS_HEADER + "\n" if end == 0 else ""
            if end:
                fh.seek(end - 1)
                before = "" if fh.read(1) == b"\n" else "\n"
            # A name that is no valid text is recorded with "?" in it.
            fh.write(f"{before}{line}\n".encode("utf-8", "replace"))
    except OSError as exc:
        logger.warning("The validation of %s could not be recorded: %s",
                       target.name, exc)


def _parse_checks(text: str) -> Mapping[int, CheckRecord]:
    """The newest check per taxid; a line that is no record is skipped."""
    found: Dict[int, CheckRecord] = {}
    for line in text.splitlines():
        try:
            when, organism, taxid, method = line.split("\t")
            time = datetime.fromisoformat(when)
            if time.tzinfo is None or method not in _METHODS_OF:
                continue
            found[int(taxid)] = CheckRecord(time, organism, int(taxid), method)
        except ValueError:
            continue
    return MappingProxyType(found)


def on_demand_checks(results_dir: Any) -> Mapping[int, CheckRecord]:
    """The newest check made on demand per organism (by the taxid its reads
    are counted under) in ``results_dir``; empty without a record.

    One ``os.stat`` while the file is unchanged. A file that cannot be read
    is logged and tried again on the next call: the results do not depend on
    it, only the note of when they were made.
    """
    if not results_dir:
        return NO_CHECKS
    path = os.path.join(os.path.abspath(results_dir), "on_demand_validation",
                        CHECKS_FILE)
    try:
        st = os.stat(path)
        stamp = st.st_mtime_ns, st.st_size, st.st_ino
        with _checks_lock:
            held = _checks_memo.get(path)
            if held is not None and held[0] == stamp:
                _checks_memo.move_to_end(path)
                return held[1]
        with open(path, encoding="utf-8", errors="replace") as fh:
            checks = _parse_checks(fh.read())
    except (FileNotFoundError, NotADirectoryError):
        return NO_CHECKS
    except OSError as exc:
        logger.warning("The record of the on-demand validations could not be "
                       "read: %s", exc)
        return NO_CHECKS
    with _checks_lock:
        _checks_memo[path] = (stamp, checks)
        while len(_checks_memo) > _MEMO_MAX:
            _checks_memo.popitem(last=False)
    return checks
