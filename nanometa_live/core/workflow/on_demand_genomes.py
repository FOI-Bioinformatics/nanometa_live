"""The reference genome an on-demand validation aligns against (plan 4g).

The organism is named by the taxid its reads are counted under, while a
genome file is named by the number the preparation stored it under: the
watchlist entry's database taxid, else its own. ``genome_of`` looks under
each, and ``fetch_genome`` fetches a missing one the way the preparation does
(``download_entry`` and the batch download), which keeps the number a genome
is stored under apart from the number NCBI may be asked about.

A number means an organism only within one numbering, and nothing tells a
grafted node of a database from a backbone one. Two rules follow.

The number of a row that is not on the watchlist is never sent to NCBI, on
any database: its genome is looked up by name only. NCBI is asked first, which
knows viruses and eukaryotes too; a number is used when NCBI returned it for
an organism of that name. GTDB is asked as well for a bacterium or archaeon,
and when NCBI gave no such organism. A watchlist entry is asked about by the
NCBI taxid and the name it carries. For both, a genome found by GTDB's search
is used only when its species is the one asked for (``species_names``). One of
another species is not downloaded, so none is left under the number. The
preparation's own fetch does not compare.

A stored file is checked by name where its number may be another organism's:
for a row that is not on the watchlist always, and for a watchlist entry on a
database whose taxids are not NCBI's, unless the number is the one the
preparation stores that entry's genome under. A file recorded for an organism
of another name is then not used (``1392.fasta`` can be the *B. anthracis*
genome while node 1392 is *B. subtilis*). A synonym counts as another name; a
file with no recorded name is used.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple

import requests

from nanometa_live.core.taxonomy.species_names import plain_name, same_species
from nanometa_live.core.taxonomy.taxonomy_api import get_ncbi_client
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
    "Watchlist & Preparation page and try again.")
NOT_FOUND_BY_NAME = (
    "No reference genome could be found and fetched by the name {name}; an "
    "organism that is not on the watchlist is looked up by name only. Import "
    "a genome on the Watchlist & Preparation page and try again.")
OTHER_GENOME = (
    "The genome stored under this organism's number belongs to another "
    "organism, so {name} was not validated against it.")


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
    names = {plain_name(n) for n in (target.name, entry.get("name"),
                                 *(entry.get("names_alt") or ()))}
    for number, own in _candidates(target):
        path = genomes_dir / f"{number}.fasta"
        if not _genome_file_looks_valid(path):
            continue
        if not own and not (taxids_are_ncbi and target.entry):
            if stored is None:
                stored = _stored_names(genomes_dir)
            name = plain_name(stored.get(str(number)))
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


def _ncbi_number(name: str) -> Optional[int]:
    """NCBI's taxid of the organism called ``name``, or None. The client's
    search also matches single words and other names, so the answer counts
    only when its scientific name is ``name``."""
    try:
        found = get_ncbi_client().search_by_name(name)
    except (requests.exceptions.RequestException, ValueError, AttributeError,
            KeyError, TypeError) as exc:
        logger.warning("NCBI could not be asked about %s: %s", name, exc)
        return None
    if found is None or not same_species(found.sciname, name):
        return None
    return found.taxid


def _request(target: ValidationTarget) -> Dict[str, Any]:
    """The batch download's entry for ``target``.

    The number of a row that is not on the watchlist is given as
    ``db_taxid``, which names the file and is never asked about;
    ``taxid_ncbi`` is the number NCBI itself gave for the name.
    """
    return download_entry(target.entry or {
        "db_taxid": target.taxid, "taxid_ncbi": _ncbi_number(target.name),
        "name": target.name})


def fetch_genome(target: ValidationTarget, manager: Any, *,
                 taxids_are_ncbi: bool, data_dir: Path,
                 holder: str) -> Path:
    """Fetch the genome of ``target`` into ``manager``'s cache and return its
    file, holding the installation's preparation lock for the fetch only.

    Raises ``ValidationFailed``: with the busy sentence when a preparation
    runs, and otherwise when no usable genome came of it.
    """
    try:
        with preparation_lock(data_dir, holder, FETCH_WHAT):
            fetched = manager.download_genomes_batch(
                [_request(target)], max_workers=1, same_species=True)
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
    sentence = NO_GENOME if target.entry else NOT_FOUND_BY_NAME
    raise ValidationFailed(sentence.format(name=target.name))
