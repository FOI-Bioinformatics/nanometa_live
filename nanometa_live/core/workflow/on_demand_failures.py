"""The checks of an on-demand validation that failed (plan 4g, Task 7).

nanometanf ignores exit 1 and 2 of BLAST and minimap2, so one organism's
failed check does not end a run, and Nextflow ends with 0. The task publishes
nothing, and the files of an earlier check of the pair stay where they are.
What names the failure is the marker the task's ``afterScript`` writes under
``pipeline_info/lost_inputs/``.

A marker belongs to a launch when its file was not there, as it now is, just
before that launch (``marker_stamps``). Times are not compared, so no margin
for clocks or for a short launch is needed. The validation lock and the run
lock keep other launches out of the folder meanwhile.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from nanometa_live.core.workflow.validation_models import FailedPart

logger = logging.getLogger(__name__)

#: The pipeline's validation stages and the method each one is.
_METHOD_OF = {"BLASTN_VALIDATION": "blast", "MINIMAP2_VALIDATION": "minimap2"}

Stamps = Dict[str, Tuple[int, int, int]]


def _markers(results_dir: Path) -> List[Path]:
    return sorted((results_dir / "pipeline_info" / "lost_inputs").glob("*.json"))


def marker_stamps(results_dir: Path) -> Stamps:
    """What identifies each marker file now, by its name."""
    stamps = {}
    for path in _markers(results_dir):
        try:
            found = path.stat()
        except OSError:
            continue
        stamps[path.name] = (found.st_mtime_ns, found.st_ino, found.st_size)
    return stamps


def _organisms(marker: Dict[str, Any]) -> set:
    """The taxids in the names of the reads the task was given. The marker
    has no field for the organism."""
    names = marker.get("input_files")
    return {int(found) for name in (names if isinstance(names, list) else ())
            for found in re.findall(r"_taxid(\d+)\.[^/]*$", str(name))}


def failed_checks(results_dir: Path, taxid: int,
                  before: Stamps) -> Tuple[Tuple[FailedPart, ...], str]:
    """The checks of ``taxid`` that failed since ``before`` was taken, and
    their markers as text for a log.

    A marker of a validation stage that names no organism is counted: the
    failed check may be this one's, and an earlier figure must not be given
    as a new one.
    """
    parts, texts = set(), []
    for name, stamp in marker_stamps(results_dir).items():
        if before.get(name) == stamp:
            continue
        try:
            text = (results_dir / "pipeline_info" / "lost_inputs"
                    / name).read_text(encoding="utf-8", errors="replace")
            marker = json.loads(text)
            method = _METHOD_OF.get(str(marker.get("stage")))
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("The marker %s of a failed task could not be "
                           "read: %s", name, exc)
            continue
        if method is None:
            continue
        organisms = _organisms(marker)
        if organisms and taxid not in organisms:
            logger.warning("The check of another organism failed in this "
                           "validation: %s", name)
            continue
        parts.add(FailedPart(str(marker.get("sample")), method))
        texts.append(f"--- {name} ---\n{text}\n")
    return tuple(sorted(parts, key=lambda p: (p.sample, p.method))), "".join(texts)
