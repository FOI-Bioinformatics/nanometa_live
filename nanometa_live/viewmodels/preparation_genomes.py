"""The genome cache as the Preparation page counts it (plan 4e, Task 7).

One rule names an organism's genome: ``genome_taxid_for_entry`` (the
database taxid first, F4). Genomes are counted and listed for the
switched-on watchlist only (F5), one per genome taxid as preparation
fetches them. Delete All deletes every genome the cache's metadata holds,
and states how many belong to no switched-on organism (F6).

The genome manager is read through ``has_genome``, ``has_blast_db`` and a
copy of its metadata, never through ``get_all_genomes``: that scans the
genome folder and can look a name up at NCBI and build BLAST databases,
which a read must not do.

Plain functions; no pydantic (the Dash app imports this module).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.genome_manager import GenomeMetadata
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.mobile_lab_preparer import (
    genome_taxid_for_entry)

logger = logging.getLogger(__name__)

#: Dash's source labels (``create_genome_item``).
SOURCE_LABELS = {"gtdb": "GTDB", "ncbi": "NCBI", "ncbi_virus": "NCBI Virus",
                 "ncbi_cli": "NCBI", "discovered": "Local"}

_MIB = 1024 * 1024


def _switched_on(entry: Mapping[str, Any]) -> bool:
    """An entry without an ``enabled`` flag counts as switched on."""
    return entry.get("enabled") is not False


def size_text(size_bytes: int) -> str:
    """Dash's size: megabytes to two decimals, "0 MB" for nothing."""
    return f"{round(size_bytes / _MIB, 2) if size_bytes else 0} MB"


def cached_metadata(genome_manager) -> Dict[int, Any]:
    """A copy of the genome manager's metadata (taxid to
    ``GenomeMetadata``): what Delete All deletes. No scan."""
    return dict(getattr(genome_manager, "_metadata", None) or {})


class CacheReader:
    """The genome cache in ``cache_dir`` read as the genome manager reads
    it (its metadata file, ``genomes/<taxid>.fasta`` and the BLAST index
    file ``blast/<taxid>.fasta.nhr``), changing nothing: no folder is
    created, no leftover swept, no name looked up and no BLAST database
    built, which constructing a ``GenomeDownloadManager`` does."""

    def __init__(self, cache_dir: str):
        self.cache_dir = Path(os.path.expanduser(cache_dir)).resolve()
        self.genomes_dir = self.cache_dir / "genomes"
        self.blast_dir = self.cache_dir / "blast"
        self._metadata: Dict[int, Any] = {}
        try:
            raw = json.loads((self.cache_dir / "genome_metadata.json")
                             .read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError) as exc:
            # The manager reads such a file as empty too (and logs it).
            logger.debug("Genome metadata unreadable: %s", type(exc).__name__)
            raw = {}
        for key, value in (raw.items() if isinstance(raw, dict) else ()):
            try:
                self._metadata[int(key)] = GenomeMetadata.from_dict(value)
            except (TypeError, ValueError):
                continue

    def has_genome(self, taxid: int) -> bool:
        meta = self._metadata.get(taxid)
        if meta is not None and Path(meta.fasta_path).exists():
            return True
        return (self.genomes_dir / f"{taxid}.fasta").exists()

    def has_blast_db(self, taxid: int) -> bool:
        return (self.blast_dir / f"{taxid}.fasta.nhr").exists()


def cache_dir_of(config: Mapping[str, Any]) -> str:
    """The genome folder preparation uses and the view counts: the
    configured genome folder, else the data folder (R9)."""
    return (config.get("genome_cache_dir")
            or str(NanometaPaths.from_config(dict(config)).data_dir))


def genome_cache(cache_dir: str):
    """The process's genome manager when it is this folder's, else a
    ``CacheReader`` of the folder: a read never constructs or replaces the
    process's manager."""
    from nanometa_live.core.utils import genome_manager as gm
    held = gm._genome_manager
    wanted = Path(cache_dir).expanduser().resolve()
    if held is not None and Path(held.cache_dir) == wanted:
        return held
    return CacheReader(str(wanted))


@dataclass(frozen=True)
class GenomeCount:
    """The switched-on watchlist's genomes: (genome taxid, entry) of each
    present and each missing genome in watchlist order, how many present
    ones have a BLAST database, and the present genomes' size."""
    present: List[Tuple[int, Mapping[str, Any]]]
    missing: List[Tuple[int, Mapping[str, Any]]]
    with_blast: int
    size_bytes: int

    @property
    def wanted(self) -> int:
        return len(self.present) + len(self.missing)

    @property
    def present_taxids(self) -> List[int]:
        return [taxid for taxid, _entry in self.present]


def switched_on_targets(entries: Sequence[Mapping[str, Any]]
                        ) -> List[Tuple[int, Mapping[str, Any]]]:
    """(genome taxid, entry) of the switched-on watchlist, one per genome
    taxid, in watchlist order: the genomes preparation fetches."""
    targets = []
    seen = set()
    for entry in entries:
        if not _switched_on(entry):
            continue
        taxid = genome_taxid_for_entry(entry)
        if not taxid or taxid in seen:
            continue
        seen.add(taxid)
        targets.append((int(taxid), entry))
    return targets


def count_genomes(entries: Sequence[Mapping[str, Any]], genome_manager,
                  metadata: Optional[Mapping[int, Any]] = None) -> GenomeCount:
    """Count the switched-on watchlist's genomes in the cache."""
    metadata = cached_metadata(genome_manager) if metadata is None else metadata
    present, missing = [], []
    with_blast = size = 0
    for taxid, entry in switched_on_targets(entries):
        if genome_manager.has_genome(taxid):
            present.append((taxid, entry))
            if genome_manager.has_blast_db(taxid):
                with_blast += 1
            meta = metadata.get(taxid)
            size += int(getattr(meta, "file_size", 0) or 0)
        else:
            missing.append((taxid, entry))
    return GenomeCount(present, missing, with_blast, size)


def delete_all_counts(entries: Sequence[Mapping[str, Any]],
                      metadata: Mapping[int, Any]) -> Tuple[int, int]:
    """(genomes Delete All deletes, those of no switched-on organism)."""
    wanted = {taxid for taxid, _entry in switched_on_targets(entries)}
    count = len(metadata)
    return count, sum(1 for taxid in metadata if taxid not in wanted)


def entry_name(entry: Mapping[str, Any], taxid: int) -> str:
    return str(entry.get("name") or f"taxid {taxid}")


def present_row_fields(taxid: int, meta: Any, has_blast: bool
                       ) -> Dict[str, Any]:
    """The cache's facts of one present genome, no path."""
    source = str(getattr(meta, "source", "") or "") if meta else ""
    return {
        "source": SOURCE_LABELS.get(source, source.upper()) if source else None,
        "kingdom": (getattr(meta, "kingdom", None) or None) if meta else None,
        "accession": (getattr(meta, "accession", None) or None) if meta else None,
        "blast": bool(has_blast),
        "size_text": size_text(int(getattr(meta, "file_size", 0) or 0)
                               if meta else 0),
    }
