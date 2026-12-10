"""The reference genome an on-demand validation aligns against (plan 4g).

The organism is named by the taxid its reads are counted under. A number
means an organism only within one numbering, and the genome cache is shared
by every database of the installation, so a number alone never decides.

**An organism that is not on the watchlist** has no number anyone can be asked
about: nothing tells a grafted node of a database from a backbone one. Its
genome is looked up by name only, and is kept apart from the shared cache, in
``<genomes>/on_demand/``, in a file named by the number and the name
(``on_demand_file``). The preparation stores its genomes as
``<genomes>/<taxid>.fasta`` and answers such a file as the genome of whichever
entry has that number, so one put there for another organism would be used by
the next main run. The shared file is used for such a row only when the name
recorded for it is the row's.

**A watchlist entry** is prepared under its database taxid, else its own, and
its reads may be counted under a third number; the file is looked for under
each. On a database whose taxids are NCBI's that decides. On another one a
file recorded for an organism of another name is not used. The recorded name
of an imported or discovered file was looked up from its number and says
nothing about its content, so the file under the number the preparation uses
for the entry is then taken as it is.

**A missing genome** is fetched by the preparation's batch download. NCBI is
asked by name first (without the letters GTDB adds, which no NCBI name has),
unless the entry carries its NCBI taxid; a number is used when NCBI returned
it for an organism of that name. GTDB is asked as well for a bacterium or
archaeon, and when NCBI gave no such organism; a genome of its search is used
only when its species is the one asked for (``species_names``). One of another
species is not downloaded, so none is left behind. The preparation's own fetch
does not compare.

A synonym counts as another name unless the entry lists it.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple

import requests

from nanometa_live.core.taxonomy.species_names import (
    plain_name, same_species, without_suffixes)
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

#: The folder, inside the genome cache's, of the genomes fetched for organisms
#: that are not on the watchlist. The cache's readers take files only.
ON_DEMAND_FOLDER = "on_demand"
_FETCH_PREFIX = ".fetch-"

OFFLINE_GENOME = (
    "No reference genome of {name} is stored on this machine, and offline "
    "mode fetches none. Import one on the Watchlist & Preparation page and "
    "try again.")
OFFLINE_UNWATCHED = (
    "No reference genome of {name} is stored on this machine, and offline "
    "mode fetches none. Add the organism to the watchlist, import a genome "
    "for it on the Watchlist & Preparation page and try again.")
NO_GENOME = (
    "No reference genome of {name} could be fetched. Import one on the "
    "Watchlist & Preparation page and try again.")
NOT_FOUND_BY_NAME = (
    "No reference genome could be found and fetched by the name {name}; an "
    "organism that is not on the watchlist is looked up by name only. Add it "
    "to the watchlist, import a genome for it on the Watchlist & Preparation "
    "page and try again.")
OTHER_GENOME = (
    "The genome stored under this organism's number belongs to another "
    "organism, so {name} was not validated against it. Delete that genome on "
    "the Watchlist & Preparation page and try again.")
DAMAGED_GENOME = (
    "The genome stored for {name} holds no sequence. Delete it on the "
    "Watchlist & Preparation page and try again.")
NOT_STORED = (
    "The reference genome of {name} could not be stored: a file could not be "
    "written. Check the free disk space and the log of the application.")


def on_demand_file(target: ValidationTarget, genomes_dir: Path) -> Path:
    """Where the genome fetched for an unwatched ``target`` is kept. The short
    digest keeps two names apart that give one slug."""
    name = " ".join(target.name.split()).casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", name).strip("-")[:60].strip("-")
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    stem = "_".join(part for part in (str(target.taxid), slug, digest) if part)
    return Path(genomes_dir) / ON_DEMAND_FOLDER / f"{stem}.fasta"


def _records(genomes_dir: Path) -> Dict[str, Dict[str, Any]]:
    """The genome cache's metadata, by genome number."""
    try:
        data = json.loads((genomes_dir.parent / "genome_metadata.json")
                          .read_text(encoding="utf-8"))
        return {str(number): record for number, record in data.items()
                if isinstance(record, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def _candidates(entry: Dict[str, Any], taxid: int) -> Iterator[Tuple[int, bool]]:
    """Each number a genome of ``entry`` may be stored under, and whether that
    is the number the preparation stores this entry's genome under."""
    own = genome_cache_taxid(entry)
    seen = set()
    for number in (taxid, own, genome_fetch_taxid(entry)):
        if number and number not in seen:
            seen.add(number)
            yield number, number == own


def _watched_genome(target: ValidationTarget, genomes_dir: Path, *,
                    taxids_are_ncbi: bool) -> Tuple[Optional[Path], str]:
    """The stored genome of a watchlist entry, or None and the sentence that
    says why the file under the entry's own number was not used ("" without
    one). That file stands in the way of a download; one under another number
    may be another organism's by right."""
    entry = target.entry or {}
    names = {plain_name(n) for n in (target.name, entry.get("name"),
                                     *(entry.get("names_alt") or ()))}
    records = {} if taxids_are_ncbi else _records(genomes_dir)
    refused = ""
    for number, own in _candidates(entry, target.taxid):
        path = genomes_dir / f"{number}.fasta"
        if not path.exists():
            continue
        if not _genome_file_looks_valid(path):
            refused = DAMAGED_GENOME if own else refused
            continue
        record = records.get(str(number), {})
        # An import or a discovered file: named after its number.
        by_number = own and record.get("is_representative") is False
        stored = plain_name(record.get("species_name"))
        if stored and stored not in names and not by_number:
            logger.warning("Genome %s is stored for %s and is not used for %s",
                           path, record["species_name"], target.name)
            refused = OTHER_GENOME if own else refused
            continue
        return path, ""
    return None, refused


def genome_of(target: ValidationTarget, genomes_dir: Path, *,
              taxids_are_ncbi: bool) -> Optional[Path]:
    """The stored genome of ``target``, or None. A file that is not a FASTA
    is passed over."""
    genomes_dir = Path(genomes_dir)
    if target.entry:
        return _watched_genome(target, genomes_dir,
                               taxids_are_ncbi=taxids_are_ncbi)[0]
    path = on_demand_file(target, genomes_dir)
    if _genome_file_looks_valid(path):
        return path
    path = genomes_dir / f"{target.taxid}.fasta"
    stored = _records(genomes_dir).get(str(target.taxid), {})
    if (same_species(stored.get("species_name"), target.name)
            and _genome_file_looks_valid(path)):
        return path
    return None


def offline_sentence(target: ValidationTarget, genomes_dir: Path, *,
                     taxids_are_ncbi: bool) -> str:
    """Why ``target`` has no genome where none can be fetched."""
    if target.entry:
        refused = _watched_genome(target, Path(genomes_dir),
                                  taxids_are_ncbi=taxids_are_ncbi)[1]
        return (refused or OFFLINE_GENOME).format(name=target.name)
    return OFFLINE_UNWATCHED.format(name=target.name)


def _ncbi_number(name: str) -> Optional[int]:
    """NCBI's taxid of the organism called ``name``, or None. The client's
    search also matches single words and other names, so the answer counts
    only when its scientific name is ``name``."""
    try:
        found = get_ncbi_client().search_by_name(without_suffixes(name))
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
    ``db_taxid``, which names the file and is never asked about. Without an
    NCBI number, ``taxid_ncbi`` is the one NCBI itself gave for the name.
    """
    entry = download_entry(target.entry or {
        "db_taxid": target.taxid, "name": target.name})
    if not genome_fetch_taxid(entry):
        entry["taxid_ncbi"] = _ncbi_number(entry["name"] or target.name)
    return entry


def _download(target: ValidationTarget, manager: Any) -> Optional[Path]:
    fetched = manager.download_genomes_batch(
        [_request(target)], max_workers=1, same_species=True)
    return next((Path(path) for path in fetched.values() if path), None)


def _fetch_apart(target: ValidationTarget, manager: Any) -> Optional[Path]:
    """Fetch the genome of an unwatched organism into a folder of its own and
    move it to ``on_demand_file``. Called under the preparation lock, so a
    fetch folder found here was left by a process that was killed."""
    place = on_demand_file(target, Path(manager.genomes_dir))
    place.parent.mkdir(parents=True, exist_ok=True)
    for left in place.parent.glob(f"{_FETCH_PREFIX}*"):
        shutil.rmtree(left, ignore_errors=True)
    folder = Path(tempfile.mkdtemp(prefix=_FETCH_PREFIX, dir=place.parent))
    try:
        path = _download(target, manager.in_folder(folder))
        if path is None or not _genome_file_looks_valid(path):
            return None
        os.replace(path, place)
        return place
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def fetch_genome(target: ValidationTarget, manager: Any, *,
                 taxids_are_ncbi: bool, data_dir: Path,
                 holder: str) -> Path:
    """Fetch the genome of ``target`` and return its file, holding the
    installation's preparation lock for the fetch only. A watchlist entry's
    goes into ``manager``'s cache, another organism's beside it.

    Raises ``ValidationFailed``: with the busy sentence when a preparation
    runs, and otherwise when no usable genome came of it.
    """
    refused = ""
    try:
        with preparation_lock(data_dir, holder, FETCH_WHAT):
            if target.entry:
                _download(target, manager)
                # The download answers a file that was already there too, so
                # the rule that reads the cache decides about it.
                genome, refused = _watched_genome(
                    target, Path(manager.genomes_dir),
                    taxids_are_ncbi=taxids_are_ncbi)
            else:
                genome = _fetch_apart(target, manager)
    except PreparationBusy as busy:
        raise ValidationFailed(busy.sentence) from None
    except OSError:
        logger.exception("The genome of %s could not be stored", target.name)
        raise ValidationFailed(NOT_STORED.format(name=target.name)) from None
    if genome is not None:
        return genome
    sentence = refused or (NO_GENOME if target.entry else NOT_FOUND_BY_NAME)
    raise ValidationFailed(sentence.format(name=target.name))
