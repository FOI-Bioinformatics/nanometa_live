"""The genome lists of on-demand validation (plan 4g, planning ruling P1).

``<results>/on_demand_validation/pathogen_genomes.json`` is the cumulative
list: the organisms whose on-demand validation succeeded, and the main run's.
A launch is handed a copy of it with the new organism added,
``pathogen_genomes.launch.json``, because nanometanf rebuilds its aggregate
over exactly the organisms it is handed. The organism joins the cumulative
list only after its validation succeeded, so one that failed, was cancelled
or was killed is not run again by every later validation, and nothing has to
be taken back.
"""

import json
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Optional, Tuple

try:
    import fcntl
except ImportError:
    fcntl = None  # Windows: file locking not available

from nanometa_live.core.workflow.on_demand_helpers import _is_int_str

logger = logging.getLogger(__name__)

# Single accumulating pathogen genomes JSON. Living in the validator's
# ``validation_dir`` keeps it next to the validation outputs nanometanf
# writes; the same path is read back across calls so each on-demand request
# appends its taxid to a stable file rather than starting fresh.
PATHOGEN_GENOMES_FILENAME = "pathogen_genomes.json"

#: What one launch is handed; written anew for each.
LAUNCH_FILENAME = "pathogen_genomes.launch.json"


def load_pathogen_genomes(validation_dir: Path) -> Dict[str, str]:
    """The cumulative mapping (taxid -> genome FASTA path) together with the
    main run's launch copy, ``<results>/pipeline_input/pathogen_genomes.json``.

    nanometanf's AGGREGATE_VALIDATION_RESULTS rebuilds
    ``validation/validation_results.json`` over exactly the taxids in the
    file it is handed, so a list without the main run's organisms drops their
    results from the aggregate (2026-08-18). The main run's list is read
    every time, not only the first: a Continue can have added organisms since.
    For an organism in both, the cumulative entry counts while its genome
    exists. A main-run entry whose genome is gone is left out (the pipeline
    fails on a path it cannot stage), and a damaged file reads as empty."""
    mapping = {}
    main_run = _read_mapping(
        validation_dir.parent / "pipeline_input" / PATHOGEN_GENOMES_FILENAME)
    for taxid, path in main_run.items():
        if Path(path).is_file():
            mapping[taxid] = path
        else:
            logger.warning("Main-run pathogen_genomes entry %s dropped: "
                           "genome missing at %s", taxid, path)
    cumulative = _read_mapping(validation_dir / PATHOGEN_GENOMES_FILENAME)
    for taxid, path in cumulative.items():
        if taxid not in mapping or Path(path).is_file():
            mapping[taxid] = path
    return mapping


def _read_mapping(path: Path) -> Dict[str, str]:
    """A genome list file, or empty when it is missing or damaged."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a mapping")
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError) as e:
        logger.warning("Genome list %s unreadable and left out: %s", path, e)
        return {}


def save_pathogen_genomes(validation_dir: Path, mapping: Dict[str, str],
                          filename: str = PATHOGEN_GENOMES_FILENAME) -> Path:
    """Atomically rewrite a genome list (the cumulative one by default)."""
    path = validation_dir / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w") as f:
        json.dump(mapping, f, indent=2, sort_keys=True)
    tmp.replace(path)
    return path


@contextmanager
def locked_pathogen_genomes_file(validation_dir: Path):
    """Hold an exclusive, blocking file lock across a pathogen_genomes.json
    read-modify-write.

    Without it two writers could each load the list, add an organism and
    save, and the second save would drop the first one's. One installation
    runs one validation at a time (``validation_lock``); two installations
    can have the same results folder open. The lock is a small ``.lock``
    file of its own, so a reader that just opens the JSON is unaffected.
    """
    lock_path = validation_dir / (PATHOGEN_GENOMES_FILENAME + ".lock")
    validation_dir.mkdir(parents=True, exist_ok=True)
    lock_fd = open(lock_path, "w")
    try:
        if fcntl:
            fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if fcntl:
            fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
        lock_fd.close()


def _numbered(mapping: Dict[str, str]) -> Dict[str, str]:
    """The mapping without keys that are no taxid (a damaged earlier file):
    the taxid list is sorted by number and the pipeline filters by it."""
    return {k: v for k, v in mapping.items() if _is_int_str(k)}


def write_launch_list(
    validation_dir: Path, taxid: int, genome_fasta: Path
) -> Tuple[Path, Dict[str, str]]:
    """Write the list one launch is handed: the cumulative list, which is not
    changed, plus ``taxid``. Returns its path and the mapping.

    A listed genome that has been deleted since is left out: the pipeline stops on a path it cannot stage. Raises
    ``OSError`` when the list cannot be written.
    """
    with locked_pathogen_genomes_file(validation_dir):
        mapping = {}
        for key, path in _numbered(load_pathogen_genomes(validation_dir)).items():
            if Path(path).is_file():
                mapping[key] = path
            else:
                logger.warning("Genome of taxid %s is missing at %s; it is "
                               "left out of this validation", key, path)
        mapping[str(taxid)] = str(genome_fasta)
        return save_pathogen_genomes(
            validation_dir, mapping, LAUNCH_FILENAME), mapping


def add_taxid_to_pathogen_genomes(
    validation_dir: Path, taxid: int, genome_fasta: Path
) -> Tuple[Optional[Path], Dict[str, str]]:
    """Merge one taxid, whose validation succeeded, into the cumulative list
    under an exclusive lock (see ``locked_pathogen_genomes_file``).

    Returns ``(mapping_file_path, mapping)``, or ``(None, {})`` with the
    cause logged when the list could not be written: the validation's results
    are published all the same, and the next one leaves this organism out of
    the pipeline's aggregate.
    """
    try:
        with locked_pathogen_genomes_file(validation_dir):
            mapping = _numbered(load_pathogen_genomes(validation_dir))
            mapping[str(taxid)] = str(genome_fasta)
            path = save_pathogen_genomes(validation_dir, mapping)
            return path, mapping
    except (PermissionError, OSError, TypeError, ValueError) as e:
        logger.exception(f"Failed to write pathogen genomes JSON: {e}")
        return None, {}
