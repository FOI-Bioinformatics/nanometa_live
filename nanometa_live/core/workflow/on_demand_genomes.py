"""The reference genome an on-demand validation aligns against (plan 4g).

The organism is named by the taxid its reads are counted under, while a
genome file is named by the number the preparation stored it under: the
watchlist entry's database taxid, else its own. ``genome_of`` looks under
each, and ``fetch_genome`` fetches a missing one the way the preparation does
(``download_entry`` and the batch download), which keeps the number a genome
is stored under apart from the number NCBI may be asked about.

A number means an organism only within one numbering. On a database whose
taxids are not NCBI's, ``1392.fasta`` can be the genome an entry was prepared
with under its NCBI number while the database's node 1392 is something else,
so there a file stored for an organism of another name is not used.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple

from nanometa_live.core.utils.genome_manager import (
    genome_cache_taxid, genome_fetch_taxid)
from nanometa_live.core.workflow.mobile_lab_preparer import download_entry
from nanometa_live.core.workflow.on_demand_helpers import (
    _genome_file_looks_valid)
from nanometa_live.core.workflow.preparation_state import (
    PreparationBusy, preparation_lock)
from nanometa_live.core.workflow.validation_models import (
    ValidationFailed, ValidationTarget)

logger = logging.getLogger(__name__)

#: What the preparation lock names while the genome is fetched.
FETCH_WHAT = "Download genome for validation"

NO_GENOME = (
    "No reference genome of {name} could be fetched. Import one on the "
    "Preparation page and try again.")
OTHER_GENOME = (
    "The genome stored under this organism's number belongs to another "
    "organism, so {name} was not validated against it.")

#: GTDB's suffix on a genus or species it has split ("Bacillus_A anthracis").
_GTDB_SUFFIX = re.compile(r"(?<=[A-Za-z])_[A-Z]{1,2}(?=\s|$)")


def _plain(name: Any) -> str:
    """A name without GTDB's suffixes, for comparing organisms."""
    return " ".join(_GTDB_SUFFIX.sub("", str(name or "")).casefold().split())


def _candidates(target: ValidationTarget) -> Iterator[Tuple[int, bool]]:
    """Each number a genome of ``target`` may be stored under, and whether
    that is the number the preparation stores this entry's genome under."""
    own = genome_cache_taxid(target.entry) if target.entry else 0
    seen = set()
    for number in (target.taxid, own,
                   genome_fetch_taxid(target.entry) if target.entry else 0):
        if number and number not in seen:
            seen.add(number)
            yield number, number == own


def _stored_names(genomes_dir: Path) -> Dict[str, str]:
    """Organism per genome number, from the genome cache's metadata."""
    try:
        data = json.loads((genomes_dir.parent / "genome_metadata.json")
                          .read_text(encoding="utf-8"))
        return {str(number): str(record.get("species_name") or "")
                for number, record in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def _look(target: ValidationTarget, genomes_dir: Path, *,
          taxids_are_ncbi: bool) -> Tuple[Optional[Path], bool]:
    """The genome, and whether a file was passed over as another
    organism's."""
    stored: Optional[Dict[str, str]] = None
    another = False
    entry = target.entry or {}
    names = {_plain(n) for n in (target.name, entry.get("name"),
                                 *(entry.get("names_alt") or ()))}
    for number, own in _candidates(target):
        path = genomes_dir / f"{number}.fasta"
        if not _genome_file_looks_valid(path):
            continue
        if not own and not taxids_are_ncbi:
            if stored is None:
                stored = _stored_names(genomes_dir)
            name = _plain(stored.get(str(number)))
            if name and name not in names:
                logger.warning(
                    "Genome %s is stored for %s and is not used for %s",
                    path, stored[str(number)], target.name)
                another = True
                continue
        return path, another
    return None, another


def genome_of(target: ValidationTarget, genomes_dir: Path, *,
              taxids_are_ncbi: bool) -> Optional[Path]:
    """The stored genome of ``target``, or None: the file under the reads'
    taxid, else the one the preparation stores for the entry, else the
    entry's NCBI-named one. A file that is not a FASTA is passed over."""
    return _look(target, Path(genomes_dir),
                 taxids_are_ncbi=taxids_are_ncbi)[0]


def _request(target: ValidationTarget, *, taxids_are_ncbi: bool) -> Dict[str, Any]:
    """The batch download's entry for ``target``.

    A number that exists only in the database is given as ``db_taxid``, which
    names the file and is never asked about: every number of a database whose
    taxids are not NCBI's, and, in an NCBI-numbered one, a node with a GTDB
    name, which was grafted in with a number of its own.
    """
    if target.entry:
        return download_entry(target.entry)
    if taxids_are_ncbi and not _GTDB_SUFFIX.search(target.name):
        return download_entry({"taxid": target.taxid, "name": target.name})
    return download_entry({"db_taxid": target.taxid, "name": target.name})


def fetch_genome(target: ValidationTarget, manager: Any, *,
                 taxids_are_ncbi: bool, data_dir: Path,
                 holder: str) -> Path:
    """Fetch the genome of ``target`` into ``manager``'s cache and return its
    file, holding the installation's preparation lock for the fetch only.

    Raises ``ValidationFailed``: with the busy sentence when a preparation
    runs, and otherwise when no usable genome came of it.
    """
    entry = _request(target, taxids_are_ncbi=taxids_are_ncbi)
    try:
        with preparation_lock(data_dir, holder, FETCH_WHAT):
            fetched = manager.download_genomes_batch([entry], max_workers=1)
    except PreparationBusy as busy:
        raise ValidationFailed(busy.sentence) from None
    for path in fetched.values():
        if path is None:
            continue
        # The download answers a file that was already there too, so the
        # rule that reads the cache decides about the fetched one as well.
        genome, another = _look(target, Path(path).parent,
                                taxids_are_ncbi=taxids_are_ncbi)
        if genome is not None:
            return genome
        if another:
            raise ValidationFailed(OTHER_GENOME.format(name=target.name))
    raise ValidationFailed(NO_GENOME.format(name=target.name))
