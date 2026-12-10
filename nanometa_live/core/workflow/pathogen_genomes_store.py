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
    """Read the cumulative pathogen_genomes mapping (taxid -> genome FASTA
    path) if it exists. On the FIRST call (no cumulative file yet) the
    mapping is seeded from the main run's launch copy at
    ``<results>/pipeline_input/pathogen_genomes.json``.

    The seed matters because nanometanf's AGGREGATE_VALIDATION_RESULTS
    rebuilds ``validation/validation_results.json`` over exactly the taxids
    in the file it is handed: starting from an empty on-demand mapping made
    the first on-demand call SHRINK the aggregate to its single taxid,
    dropping every main-run validation from the exported raw file
    (2026-08-18). Seed entries whose genome no longer exists are dropped --
    the pipeline fails on a pathogen_genomes path it cannot stage."""
    path = validation_dir / PATHOGEN_GENOMES_FILENAME
    if not path.exists():
        return _seed_from_pipeline_input(validation_dir)
    try:
        with open(path) as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items()}
    except (json.JSONDecodeError, OSError, ValueError) as e:
        logger.warning(f"pathogen_genomes.json unreadable, starting fresh: {e}")
        return {}


def _seed_from_pipeline_input(validation_dir: Path) -> Dict[str, str]:
    """Return the main run's pathogen_genomes mapping, or empty.

    ``validation_dir`` is ``<results>/on_demand_validation``; the launch copy
    the main pipeline actually validated with is
    ``<results>/pipeline_input/pathogen_genomes.json``."""
    seed_path = (
        validation_dir.parent / "pipeline_input" / PATHOGEN_GENOMES_FILENAME
    )
    if not seed_path.exists():
        return {}
    try:
        with open(seed_path) as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        mapping = {}
        for k, v in data.items():
            if Path(str(v)).is_file():
                mapping[str(k)] = str(v)
            else:
                logger.warning(
                    "Seed pathogen_genomes entry %s dropped: genome missing "
                    "at %s", k, v,
                )
        if mapping:
            logger.info(
                "Seeded on-demand pathogen_genomes from the main run "
                f"({len(mapping)} taxid(s))"
            )
        return mapping
    except (json.JSONDecodeError, OSError, ValueError) as e:
        logger.warning(f"Main-run pathogen_genomes.json unreadable: {e}")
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

    A listed genome that has been deleted since is left out, as it is from
    the seed: the pipeline stops on a path it cannot stage. Raises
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
