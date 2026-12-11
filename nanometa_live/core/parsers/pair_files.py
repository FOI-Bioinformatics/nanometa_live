"""The validation result files of one (sample, taxid) pair, and whether they
are newer than the aggregate.

nanometanf publishes a pair's result twice: in the pair's own files
(``validation/blast/<sample>_taxid<taxid>.blast.tsv`` with its
``.blast_stats.json``, ``validation/minimap2/<...>.minimap2_stats.json``) and
in ``validation/validation_results.json``, which lists every pair. The
aggregate is written once, when a run or an on-demand check ends; a real-time
run rewrites the pair's own files for every batch. After a Continue the
aggregate is the older of the two until the session ends, and for good when
the run is stopped. ``newer_than_aggregate`` is the rule by which the parser
(``ValidationParser``), and so every page, decides.
"""

import os
import re
from pathlib import Path
from typing import Dict, FrozenSet, Mapping, NamedTuple, Optional, Tuple, Union

Pair = Tuple[str, int]

#: How much newer than the aggregate a pair's files must be, in seconds. The
#: pipeline copies its results into the folder side by side, so at the end of
#: a run a pair's files can land a moment after the aggregate made from them.
#: No batch of a continued run is classified and validated within this time.
PUBLISH_DELAY_S = 60.0

#: One result file of a pair. The bare number is the legacy naming.
_RESULT_RE = {
    "blast": re.compile(r"^(.+)_(?:taxid)?(\d+)\.blast\.tsv$"),
    "minimap2": re.compile(r"^(.+)_(?:taxid)?(\d+)\.minimap2_stats\.json$"),
}


class PairFile(NamedTuple):
    """A pair's result of one method: the file that holds it and when it was
    written."""
    path: str
    written: float


def pair_files(folder: Union[str, Path], method: str,
               sample: Optional[str] = None) -> Dict[Pair, PairFile]:
    """The result files of ``method`` in ``folder``, of one sample or of all
    (None), in the order of their names. One directory listing and one
    ``stat`` per file; a BLAST result is as new as the older of its two
    files, so a half-published one is not yet a new result."""
    try:
        names = set(os.listdir(folder))
    except OSError:
        return {}
    found: Dict[Pair, PairFile] = {}
    for name in sorted(names):
        match = _RESULT_RE[method].match(name)
        if (match is None or name.startswith("._")
                or sample not in (None, match.group(1))):
            continue
        path = os.path.join(folder, name)
        beside = name[:-len(".tsv")] + "_stats.json"
        paths = [path] + ([os.path.join(folder, beside)] if
                          method == "blast" and beside in names else [])
        try:
            written = min(os.stat(p).st_mtime for p in paths)
        except OSError:
            continue  # removed meanwhile
        found[match.group(1), int(match.group(2))] = PairFile(path, written)
    return found


def written_at(main_dir: str, sample: str, taxid: int, method: str) -> float:
    """When the pair's own result file of ``method`` in ``<main_dir>/
    validation/`` was written, as ``pair_files`` dates it; 0 without one."""
    stem = os.path.join(main_dir, "validation", method, f"{sample}_taxid{taxid}")
    if method == "minimap2":
        return _mtime(stem + ".minimap2_stats.json") or 0.0
    hits = _mtime(stem + ".blast.tsv")
    figures = _mtime(stem + ".blast_stats.json")
    return 0.0 if hits is None else min(hits, figures or hits)


def _mtime(path: str) -> Optional[float]:
    try:
        return os.stat(path).st_mtime
    except (OSError, ValueError):
        return None


def newer_than_aggregate(files: Mapping[Pair, PairFile],
                         aggregate: Union[str, Path, None]
                         ) -> FrozenSet[Pair]:
    """The pairs whose own files were written after the ``aggregate`` file,
    by more than ``PUBLISH_DELAY_S``: for them, and for this method, the
    files hold the result and the aggregate an earlier one. Empty without an
    aggregate."""
    try:
        since = os.stat(aggregate).st_mtime + PUBLISH_DELAY_S
    except (OSError, TypeError):
        return frozenset()
    return frozenset(
        pair for pair, file in files.items() if file.written > since)
