"""What an on-demand validation launch is handed besides its settings.

A launch checks one organism: ``pathogen_genomes.launch.json`` names that
organism's genome alone, and ``--taxids_to_validate`` its taxid. nanometanf
rebuilds ``validation/validation_results.json`` over the organisms a launch
checks, so the launch also hands a copy of the aggregate it replaces
(``previous_validation_results.json``, ``--validation_previous_aggregate``),
whose entries for every other organism nanometanf carries over unchanged.

Until 2026-12-13 each launch named every organism of the run and of the
earlier on-demand checks, to keep the aggregate complete; in a batch run the
main run's tasks carry a chunk number and never served the cache, so every
check ran the confirmation of every organism again (64 checks and a 1 h 38 min
BLAST on the Phase 5 rehearsal), and each one passed the 30 min limit.
"""

import json
import logging
import os
from pathlib import Path
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

#: What one launch is handed; written anew for each.
LAUNCH_FILENAME = "pathogen_genomes.launch.json"

#: The copy of the run's aggregate a launch is handed; written anew for each.
PREVIOUS_AGGREGATE_FILENAME = "previous_validation_results.json"


def _write_atomically(path: Path, write) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        write(tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_launch_list(
    validation_dir: Path, taxid: int, genome_fasta: Path
) -> Tuple[Path, Dict[str, str]]:
    """Write the genome list of one launch: ``taxid`` and its genome only.
    Returns its path and the mapping. Raises ``OSError`` when it cannot be
    written."""
    mapping = {str(taxid): str(genome_fasta)}
    path = Path(validation_dir) / LAUNCH_FILENAME

    def write(tmp: Path) -> None:
        tmp.write_text(json.dumps(mapping, indent=2, sort_keys=True),
                       encoding="utf-8")

    _write_atomically(path, write)
    return path, mapping


def write_previous_aggregate(results_dir: Path,
                             validation_dir: Path) -> Optional[Path]:
    """Copy the run's ``validation/validation_results.json`` for the launch
    to carry over, and return the copy's path.

    None when the run has no aggregate (nothing to carry over) or when it
    cannot be read as JSON: nanometanf stops on a file it cannot read, and
    without the copy the other organisms are still shown from their own
    result files. A copy left by an earlier launch is removed then, so it is
    never handed by mistake. Raises ``OSError`` when the copy cannot be
    written. A copy, not the file itself: the launch publishes over it.
    """
    source = Path(results_dir) / "validation" / "validation_results.json"
    copy = Path(validation_dir) / PREVIOUS_AGGREGATE_FILENAME
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(
                data.get("results", {}), dict):
            raise ValueError("not an aggregate")
    except FileNotFoundError:
        copy.unlink(missing_ok=True)
        return None
    except (OSError, ValueError) as exc:
        logger.warning("The run's validation aggregate cannot be read and is "
                       "not carried over: %s", exc)
        copy.unlink(missing_ok=True)
        return None
    # What was read and checked is what is handed, even if the file changes.
    _write_atomically(copy, lambda tmp: tmp.write_text(
        json.dumps(data), encoding="utf-8"))
    return copy
