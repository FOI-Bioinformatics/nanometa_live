"""
Genome Download Manager for Nanometa Live.

This module manages pathogen reference genome downloads for BLAST validation.
Supports both GTDB (bacteria/archaea) and NCBI RefSeq (other kingdoms) sources.

Usage:
    manager = GenomeDownloadManager()

    # Check what's missing
    missing = manager.get_missing_genomes(watchlist_entries)

    # Download genomes
    for entry in missing:
        path = manager.download_genome(entry)
        if path:
            manager.build_blast_db(path)
"""

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import requests

from nanometa_live.core.taxonomy.species_names import rows_of_species
from nanometa_live.core.taxonomy.taxonomy_api import get_ncbi_client
from nanometa_live.core.utils.genome_files import (
    blast_build_folder,
    install_blast_set,
    place_copy,
    place_zip_member,
    sweep_leftovers,
)

logger = logging.getLogger(__name__)


# Name-only / custom watchlist entries get a synthetic taxid in a reserved
# high band. Those are NOT real NCBI taxids, so NCBI-by-taxid lookups
# (kingdom, accession, datasets-by-taxid) must be skipped for them -- they
# resolve only via the species-name (GTDB) path.
from nanometa_live.core.taxonomy.pseudo_taxid import (  # noqa: E402
    PSEUDO_TAXID_BASE as _PSEUDO_TAXID_MIN,  # noqa: F401  re-export
    is_real_ncbi_taxid as _is_real_ncbi_taxid,
)


def _kingdom_from_gtdb_taxonomy(gtdb_taxonomy) -> Optional[str]:
    """Derive Bacteria/Archaea from a GTDB taxonomy string (d__Bacteria/...)."""
    if not gtdb_taxonomy:
        return None
    low = str(gtdb_taxonomy).lower()
    if "d__archaea" in low:
        return "Archaea"
    if "d__bacteria" in low:
        return "Bacteria"
    return None


def _default_download_workers() -> int:
    """Default ThreadPoolExecutor size for genome HTTPS downloads.

    Downloads are network-bound, so we scale generously with cpu_count
    but cap at 16 to avoid hammering NCBI/GTDB endpoints. Floor of 3
    keeps tiny hosts (laptops with 2-4 cores) usable.
    """
    return max(3, min(os.cpu_count() or 4, 16))


def _default_blast_build_workers() -> int:
    """Default ThreadPoolExecutor size for parallel makeblastdb invocations.

    Each makeblastdb is CPU-bound and consumes 1-2 cores; cap concurrent
    builds at half the host's cpus to leave headroom for the GUI server
    process. Floor of 2 preserves the prior default for small hosts.
    """
    return max(2, min((os.cpu_count() or 4) // 2, 8))


# GTDB API endpoint
GTDB_API_BASE = "https://api.gtdb.ecogenomic.org"

# NCBI Datasets API
NCBI_DATASETS_API = "https://api.ncbi.nlm.nih.gov/datasets/v2"


@dataclass
class GenomeMetadata:
    """Metadata for a downloaded genome."""

    taxid: int
    species_name: str
    accession: str  # GCF_/GCA_ accession
    source: str  # "gtdb" or "ncbi"
    kingdom: str  # "Bacteria", "Archaea", "Fungi", etc.
    fasta_path: str
    blast_db_path: Optional[str] = None
    download_date: str = field(default_factory=lambda: datetime.now().isoformat())
    file_size: int = 0
    is_representative: bool = True
    gtdb_taxonomy: Optional[str] = None
    ncbi_taxonomy: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GenomeMetadata":
        """Create from dictionary."""
        return cls(**data)


def _extract_fasta_accession(fasta_path: Path) -> Optional[str]:
    """Extract the first accession from a FASTA file header.

    Parses the first line of the FASTA file and extracts common NCBI
    accession patterns (e.g. NC_003461.1, GCF_000009045.1).

    Returns:
        Accession string, or None if no recognisable accession found.
    """
    accession_pattern = re.compile(
        r'((?:NC|NZ|NW|NT|AC|GCF|GCA)_[A-Z]*\d+(?:\.\d+)?)'
    )
    try:
        with open(fasta_path, 'r') as f:
            header = f.readline(1024)
        if header.startswith('>'):
            match = accession_pattern.search(header)
            if match:
                return match.group(1)
    except (OSError, UnicodeDecodeError):
        pass
    return None


def _validate_fasta(fasta_path: Path) -> bool:
    """Validate that a file is a valid FASTA file.

    Checks that the file is non-empty, starts with a header line ('>'),
    and contains only valid nucleotide/amino-acid sequence characters.

    Args:
        fasta_path: Path to the FASTA file to validate.

    Returns:
        True if the file appears to be a valid FASTA, False otherwise.
    """
    valid_seq_chars = set("ACGTNURYSWKMBDHVacgtnuryswkmbdhv.-\n\r\t ")
    try:
        size = fasta_path.stat().st_size
        if size == 0:
            logger.error(f"FASTA validation failed: {fasta_path} is empty")
            return False

        with open(fasta_path, "r") as f:
            first_line = f.readline()
            if not first_line.startswith(">"):
                logger.error(
                    f"FASTA validation failed: {fasta_path} does not start "
                    f"with a header line ('>')"
                )
                return False

            # Check first 10000 characters of sequence data for validity
            chars_checked = 0
            for line in f:
                if line.startswith(">"):
                    continue
                for ch in line:
                    if ch not in valid_seq_chars:
                        logger.error(
                            f"FASTA validation failed: {fasta_path} contains "
                            f"invalid character '{ch}' in sequence data"
                        )
                        return False
                chars_checked += len(line)
                if chars_checked > 10000:
                    break

        return True

    except (OSError, UnicodeDecodeError) as e:
        logger.error(f"FASTA validation failed for {fasta_path}: {e}")
        return False


def genome_cache_taxid(entry) -> int:
    """The taxid a watchlist entry's reference genome is CACHED under.

    The database taxid when the entry carries one -- every bacterial
    Bioshield agent, whose own ``taxid`` is a synthetic pseudo-taxid -- else
    the entry taxid. This is the single rule every consumer must use; four
    call sites once used ``entry["taxid"]`` directly and consequently
    reported every prepared Bioshield genome as missing.
    """
    for key in ("db_taxid", "taxid"):
        try:
            value = int((entry or {}).get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value:
            return value
    return 0


def genome_fetch_taxid(entry) -> int:
    """The taxid a public database can actually be asked about.

    A real NCBI taxid (``taxid_ncbi``, else the entry taxid when that is
    itself real). Returns 0 when the entry has no NCBI identity, so callers
    fall back to a name-based lookup instead of sending an id that answers
    HTTP 400 and trips the shared per-host circuit breaker. A database graft
    id is never offered: it looks real by range alone but names a different
    organism at NCBI.
    """
    for key in ("taxid_ncbi", "taxid"):
        try:
            value = int((entry or {}).get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value and _is_real_ncbi_taxid(value):
            return value
    return 0


def normalise_download_entry(entry) -> Optional[Dict[str, Any]]:
    """Split a watchlist entry's two taxids for the download queue.

    Returns a copy carrying ``taxid`` = the taxid the genome is cached under
    and ``_fetch_taxid`` = the taxid a public database can be asked about, or
    None when the entry has no taxid at all.

    The fetch taxid is read BEFORE ``taxid`` is overwritten, and that order is
    the whole point. `genome_fetch_taxid` falls back to ``taxid`` when no
    ``taxid_ncbi`` is present, so computing it after the assignment hands it
    the database graft id -- which sits below the pseudo-taxid band and so
    passes the "is this a real NCBI taxid" check, then names a different
    organism at NCBI or nothing at all.
    """
    fetch_taxid = genome_fetch_taxid(entry)
    cache_taxid = genome_cache_taxid(entry)
    if not cache_taxid:
        return None
    normalised = dict(entry)
    normalised["taxid"] = cache_taxid
    normalised["_fetch_taxid"] = fetch_taxid
    return normalised


class GenomeDownloadManager:
    """
    Manages pathogen reference genome downloads and BLAST database building.

    Downloads reference genomes for pathogens in the watchlist:
    - Bacteria/Archaea: Uses GTDB representative genomes
    - Other kingdoms: Uses NCBI RefSeq representative genomes

    Caches downloads in ~/.nanometa/genomes/ with metadata tracking.
    """

    # Class-level per-host circuit breaker for GTDB/NCBI lookups.
    # After CIRCUIT_THRESHOLD consecutive failures the host is marked
    # OPEN for the rest of the process, subsequent calls return None
    # without firing more requests or log lines. Without this the same
    # SSL/timeout/429 failure prints once per watchlist entry (17+ for
    # a typical clinical_pathogens list).
    _host_failures: Dict[str, int] = {}
    _host_open: Dict[str, bool] = {}
    CIRCUIT_THRESHOLD = 3

    @classmethod
    def _circuit_is_open(cls, host: str) -> bool:
        return cls._host_open.get(host, False)

    @classmethod
    def _circuit_record_failure(cls, host: str, label: str, error: Exception) -> None:
        count = cls._host_failures.get(host, 0) + 1
        cls._host_failures[host] = count
        if count >= cls.CIRCUIT_THRESHOLD and not cls._host_open.get(host, False):
            cls._host_open[host] = True
            logger.warning(
                "%s unreachable after %d failures (%s); skipping further "
                "lookups for this session.",
                label, count, error,
            )

    @classmethod
    def _circuit_record_success(cls, host: str) -> None:
        cls._host_failures[host] = 0

    def __init__(self, cache_dir: Optional[str] = None, offline_mode: bool = False,
                 scan: bool = True):
        """
        Initialize the genome download manager.

        Args:
            cache_dir: Base cache directory. Defaults to ~/.nanometa
            offline_mode: If True, refuse all genome downloads
            scan: False loads the metadata file only: no folder is made, no
                leftover swept, no orphan FASTA discovered and no BLAST
                database built. For a delete that must not do a
                preparation's work inside a request (plan 4e).
        """
        if cache_dir is None:
            # Resolve from NANOMETA_DATA_DIR (set by the CLI entry
            # point from --data-dir) so this default-construction
            # branch follows the operator's chosen data directory.
            from nanometa_live.core.utils.paths import get_data_dir_from_env
            cache_dir = get_data_dir_from_env()

        # Always expand user home directory and resolve to absolute path
        self.cache_dir = Path(os.path.expanduser(cache_dir)).resolve()
        self.genomes_dir = self.cache_dir / "genomes"
        self.blast_dir = self.cache_dir / "blast"
        self.metadata_file = self.cache_dir / "genome_metadata.json"
        self.offline_mode = offline_mode

        # Create directories
        if scan:
            self.genomes_dir.mkdir(parents=True, exist_ok=True)
            self.blast_dir.mkdir(parents=True, exist_ok=True)
            sweep_leftovers(self.genomes_dir, self.blast_dir)

        # Per-taxid BLAST-build locks. Two paths build BLAST DBs and can run
        # concurrently: the auto-build on every _scan_existing_genomes (main
        # thread) and the explicit prep batch (ThreadPoolExecutor). Without a
        # guard both can launch makeblastdb on the same blast/<taxid>.fasta.*
        # output. A per-taxid lock (created under the master lock) serialises
        # builds of the same taxid; the build primitive re-checks has_blast_db
        # inside the lock so the loser is a no-op rather than a redundant build.
        self._blast_build_master_lock = threading.Lock()
        self._blast_build_locks: Dict[int, threading.Lock] = {}

        # Load existing metadata
        self._metadata: Dict[int, GenomeMetadata] = {}
        # Taxids deleted since the last save: the save merges the file's
        # entries with this manager's, so a deletion must be named to it.
        self._removed: set = set()
        self._last_errors: Dict[int, str] = {}  # taxid -> error message
        self._load_metadata()

        # Scan for existing genome files without metadata
        if scan:
            self._scan_existing_genomes()

    def in_folder(self, folder: Path) -> "GenomeDownloadManager":
        """A manager with this one's offline mode that keeps its genomes and
        metadata under ``folder``: for a genome that must not enter the
        shared cache."""
        (Path(folder) / "genomes").mkdir(parents=True, exist_ok=True)
        return type(self)(cache_dir=str(folder), scan=False,
                          offline_mode=self.offline_mode)

    def _resolve_species_name(self, taxid: int) -> Tuple[str, str]:
        """
        Resolve species name and kingdom for a taxid using NCBI API.

        Args:
            taxid: NCBI taxonomy ID

        Returns:
            Tuple of (species_name, kingdom). Returns defaults if lookup fails.
        """
        try:
            # Pass this manager's mode explicitly. A bare get_ncbi_client()
            # used to mean "offline_mode=False" and mutated the shared client,
            # so resolving a species name during genome import disarmed offline
            # mode for the rest of the process.
            ncbi_client = get_ncbi_client(offline_mode=self.offline_mode)
            result = ncbi_client.get_by_taxid(taxid)

            if result:
                species_name = result.sciname or f"Unknown (taxid {taxid})"

                # Determine kingdom from lineage or division
                kingdom = "Unknown"
                if result.lineage:
                    # Check lineage for kingdom/domain
                    for name in result.lineage:
                        name_lower = name.lower()
                        if name_lower in ("bacteria", "archaea", "fungi", "viruses", "eukaryota"):
                            kingdom = name.capitalize()
                            break
                elif result.division:
                    # Fall back to division if lineage not available
                    kingdom = result.division

                logger.info(f"Resolved taxid {taxid}: {species_name} ({kingdom})")
                return species_name, kingdom

        except (requests.exceptions.RequestException, ValueError, AttributeError,
                KeyError, TypeError) as e:
            logger.warning(f"Failed to resolve species name for taxid {taxid}: {e}")

        # Fall back to watchlist name if NCBI lookup failed
        try:
            from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
            wm = get_watchlist_manager()
            entry = wm.get_entry_by_taxid(taxid)
            if entry and entry.name:
                logger.info(f"Using watchlist name for taxid {taxid}: {entry.name}")
                return entry.name, "Unknown"
        except (ImportError, AttributeError):
            pass

        return f"Unknown (taxid {taxid})", "Unknown"

    def _scan_existing_genomes(self) -> None:
        """
        Scan the genomes directory for existing FASTA files without metadata.

        This detects genomes that were downloaded manually or by other tools,
        and creates basic metadata entries for them.
        """
        if not self.genomes_dir.exists():
            return

        # Find all FASTA files in the genomes directory
        fasta_extensions = ['.fasta', '.fna', '.fa', '.fasta.gz', '.fna.gz', '.fa.gz']
        found_new = 0

        for fasta_file in self.genomes_dir.iterdir():
            if not fasta_file.is_file():
                continue

            # Check if it's a FASTA file
            name_lower = fasta_file.name.lower()
            if not any(name_lower.endswith(ext) for ext in fasta_extensions):
                continue

            # Try to extract taxid from filename (expecting {taxid}.fasta pattern)
            stem = fasta_file.stem
            # Handle .fasta.gz by removing .fasta too
            if stem.endswith('.fasta') or stem.endswith('.fna') or stem.endswith('.fa'):
                stem = Path(stem).stem

            try:
                taxid = int(stem)
            except ValueError:
                # Filename doesn't start with a taxid number, skip
                continue

            # Skip if we already have metadata for this taxid
            if taxid in self._metadata:
                continue

            # Create metadata entry for discovered genome with resolved species name
            logger.info(f"Discovered existing genome file: {fasta_file.name} (taxid: {taxid})")

            # Resolve species name from NCBI (falls back to watchlist)
            species_name, kingdom = self._resolve_species_name(taxid)

            # Infer source from kingdom when possible
            source = "discovered"
            if kingdom == "Viruses":
                source = "ncbi_virus"
            elif kingdom in ("Bacteria", "Archaea"):
                source = "gtdb"

            # Try to extract a real accession from the FASTA header
            discovered_accession = _extract_fasta_accession(fasta_file) or "discovered"

            # Check if a BLAST DB already exists on disk
            blast_db_path = None
            existing_blast = self.get_blast_db_path(taxid)
            if existing_blast:
                blast_db_path = str(existing_blast)

            self._metadata[taxid] = GenomeMetadata(
                taxid=taxid,
                species_name=species_name,
                accession=discovered_accession,
                source=source,
                kingdom=kingdom,
                fasta_path=str(fasta_file),
                blast_db_path=blast_db_path,
                file_size=fasta_file.stat().st_size,
                is_representative=False,
            )
            found_new += 1

        if found_new > 0:
            logger.info(f"Discovered {found_new} existing genome files without metadata")
            self._save_metadata()

        # Build BLAST databases for genomes that don't have them
        self._build_missing_blast_dbs()

    def _build_missing_blast_dbs(
        self, cancelled: Callable[[], bool] = lambda: False,
    ) -> None:
        """
        Build BLAST databases for any genomes that don't have them yet.

        This runs automatically after loading/scanning genomes to ensure
        all downloaded genomes have corresponding BLAST databases.
        Also syncs metadata for existing BLAST DBs that lack blast_db_path.
        ``cancelled`` is asked before each build; no build starts after it
        returns True.
        """
        # Check if makeblastdb is available
        has_makeblastdb = bool(shutil.which("makeblastdb"))
        if not has_makeblastdb:
            logger.debug("makeblastdb not found, skipping auto-build of BLAST databases")

        built = 0
        synced = 0
        for taxid, meta in self._metadata.items():
            # Check if genome file exists
            genome_path = Path(meta.fasta_path)
            if not genome_path.exists():
                continue

            # Check if BLAST database already exists on disk
            if self.has_blast_db(taxid):
                # Sync metadata if it lacks the blast_db_path
                if meta.blast_db_path is None:
                    meta.blast_db_path = str(self.get_blast_db_path(taxid))
                    synced += 1
                continue

            if not has_makeblastdb or cancelled():
                continue

            # Build BLAST database
            logger.info(f"Building BLAST database for taxid {taxid} ({meta.species_name})")
            if self.build_blast_db(taxid):
                built += 1

        if synced > 0:
            logger.info(f"Synced blast_db_path for {synced} existing BLAST databases")
            self._save_metadata()
        if built > 0:
            logger.info(f"Built {built} missing BLAST databases")

    def _load_metadata(self) -> None:
        """Load genome metadata from cache."""
        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, "r") as f:
                    data = json.load(f)
                    for taxid_str, meta_dict in data.items():
                        self._metadata[int(taxid_str)] = GenomeMetadata.from_dict(meta_dict)
                logger.debug(f"Loaded metadata for {len(self._metadata)} genomes")
            except (FileNotFoundError, PermissionError, OSError, UnicodeDecodeError,
                    json.JSONDecodeError, ValueError, TypeError) as e:
                logger.warning(f"Failed to load genome metadata: {e}")

    def reload_metadata(self) -> None:
        """Re-read genome metadata from disk into the in-memory cache.

        Needed after a separate process -- a DiskcacheManager background worker
        importing genomes -- mutates its own in-memory ``_metadata`` and writes
        ``genome_metadata.json`` to disk, while this (main-process) singleton
        keeps a stale in-memory copy. Clearing and reloading lets the live app
        see the newly imported genomes without a restart.

        A genome held in memory that the file does not list yet is kept while
        its FASTA is on disk: a batch download in this process saves the file
        once, at its end, and a reload in between (a Dash tab following a
        change, a readiness check) dropped the genomes it had fetched, so the
        BLAST stage never built their databases (final review of plan 4e,
        A-I1). A genome another process deleted has no FASTA and is dropped.
        """
        held = self._metadata
        self._metadata = {}
        self._load_metadata()
        for taxid, meta in held.items():
            if taxid in self._metadata or taxid in self._removed:
                continue
            fasta = getattr(meta, "fasta_path", None)
            try:
                if fasta and Path(fasta).is_file():
                    self._metadata[taxid] = meta
            except OSError:
                continue

    def _save_metadata(self) -> None:
        """Save genome metadata to cache.

        Uses atomic write-then-rename so a concurrent reader (e.g. a
        second nanometa-live process sharing the same data_dir) never
        observes a half-written or zero-byte file. The fcntl lock
        scopes the read-modify-write sequence so two writers do not
        clobber each other's additions.
        """
        from nanometa_live.core.utils.atomic_write import (
            atomic_write_json, file_lock,
        )
        try:
            with file_lock(self.metadata_file):
                # Re-read inside the lock so a concurrent writer's
                # additions are merged rather than overwritten.
                disk_data: Dict[str, Any] = {}
                if self.metadata_file.exists():
                    try:
                        with open(self.metadata_file, "r") as f:
                            disk_data = json.load(f) or {}
                    except (json.JSONDecodeError, OSError):
                        disk_data = {}
                merged = dict(disk_data)
                # A genome this manager deleted leaves the file too; merging
                # alone kept its entry, so Delete All's count never fell.
                for k in self._removed - set(self._metadata):
                    merged.pop(str(k), None)
                for k, v in self._metadata.items():
                    merged[str(k)] = v.to_dict()
                atomic_write_json(self.metadata_file, merged)
                self._removed.clear()
        except (PermissionError, OSError, TypeError, ValueError) as e:
            logger.exception(f"Failed to save genome metadata: {e}")

    def get_genome_path(self, taxid: int) -> Optional[Path]:
        """
        Get path to downloaded genome for a taxid.

        Args:
            taxid: NCBI taxonomy ID

        Returns:
            Path to genome FASTA if downloaded, None otherwise
        """
        if taxid in self._metadata:
            path = Path(self._metadata[taxid].fasta_path)
            if path.exists():
                return path

        # Check for file even without metadata
        genome_file = self.genomes_dir / f"{taxid}.fasta"
        if genome_file.exists():
            return genome_file

        return None

    def get_blast_db_path(self, taxid: int) -> Optional[Path]:
        """
        Get path to BLAST database for a taxid.

        Args:
            taxid: NCBI taxonomy ID

        Returns:
            Path to BLAST database if built, None otherwise
        """
        blast_db = self.blast_dir / f"{taxid}.fasta"
        # Check for .nhr file (BLAST database index)
        if Path(f"{blast_db}.nhr").exists():
            return blast_db
        return None

    def get_last_error(self, taxid: int) -> Optional[str]:
        """Get the last download error message for a taxid, or None."""
        return self._last_errors.get(taxid)

    def has_genome(self, taxid: int) -> bool:
        """Check if genome is downloaded for a taxid."""
        return self.get_genome_path(taxid) is not None

    def has_blast_db(self, taxid: int) -> bool:
        """Check if BLAST database exists for a taxid."""
        return self.get_blast_db_path(taxid) is not None

    def get_missing_genomes(
        self,
        entries: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Get watchlist entries that don't have downloaded genomes.

        Args:
            entries: List of watchlist entry dicts with 'taxid' and 'name'

        Returns:
            List of entries without downloaded genomes
        """
        missing = []
        for entry in entries:
            taxid = genome_cache_taxid(entry)
            if taxid and not self.has_genome(taxid):
                missing.append(entry)
        return missing

    def get_kingdom(self, taxid: int) -> Optional[str]:
        """
        Determine the kingdom/domain for a taxid using NCBI API.

        Parses the XML response to extract superkingdom from the lineage,
        avoiding false matches from species names that happen to contain
        kingdom-level terms.

        Args:
            taxid: NCBI taxonomy ID

        Returns:
            Kingdom name (Bacteria, Archaea, Fungi, Viruses, etc.) or None
        """
        if self.offline_mode:
            logger.debug(f"Offline mode: skipping NCBI kingdom lookup for taxid {taxid}")
            return None
        try:
            url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
            params = {
                "db": "taxonomy",
                "id": taxid,
                "retmode": "xml"
            }

            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()

            root = ET.fromstring(response.text)

            # Check LineageEx for superkingdom and kingdom ranks
            superkingdom = None
            kingdom_name = None
            for taxon_el in root.iter("LineageEx"):
                for child in taxon_el.findall("Taxon"):
                    rank = child.findtext("Rank", "")
                    name = child.findtext("ScientificName", "")
                    if rank == "superkingdom":
                        superkingdom = name
                    elif rank == "kingdom":
                        kingdom_name = name

            if superkingdom:
                # For Eukaryota, refine to Fungi if kingdom is Fungi
                if superkingdom == "Eukaryota" and kingdom_name == "Fungi":
                    return "Fungi"
                name_map = {
                    "Bacteria": "Bacteria",
                    "Archaea": "Archaea",
                    "Eukaryota": "Eukaryota",
                    "Viruses": "Viruses",
                }
                if superkingdom in name_map:
                    return name_map[superkingdom]

            # Fallback: check the Lineage text element
            lineage = root.findtext(".//Lineage", "")
            if lineage:
                # Lineage is semicolon-separated, check first few entries
                parts = [p.strip() for p in lineage.split(";")]
                for part in parts[:3]:
                    if part in ("Bacteria", "Archaea", "Eukaryota", "Viruses"):
                        return part

            # Check Division element as last resort
            division = root.findtext(".//Division", "")
            if division:
                div_lower = division.lower()
                if div_lower == "bacteria":
                    return "Bacteria"
                elif div_lower == "archaea":
                    return "Archaea"
                elif div_lower == "viruses":
                    return "Viruses"
                elif div_lower in ("fungi", "plants", "primates", "mammals",
                                   "rodents", "invertebrates", "vertebrates"):
                    return "Eukaryota"

            return None

        except (requests.exceptions.RequestException, ET.ParseError,
                ValueError, KeyError) as e:
            logger.exception(f"Failed to get kingdom for taxid {taxid}: {e}")
            return None

    def fetch_gtdb_accession(
        self,
        species_name: str,
        same_species: bool = True,
    ) -> Optional[Tuple[str, Dict[str, Any]]]:
        """
        Get GTDB representative genome accession for a species.

        Args:
            species_name: Species name (e.g., "Escherichia coli")
            same_species: Use only a row whose species is ``species_name``,
                GTDB's letter suffixes disregarded. False takes the first
                representative whatever it is called, which no caller does
                (plan 4g question 3, answered 2026-12-19: confirmation
                testing would align against another species).

        Returns:
            Tuple of (accession, metadata_dict) or None if not found
        """
        if self.offline_mode:
            logger.debug("Offline: no GTDB lookup for '%s'", species_name)
            return None
        if self._circuit_is_open("gtdb"):
            return None
        try:
            # Format for GTDB search
            search_term = f"s__{species_name.replace(' ', '_')}"

            url = f"{GTDB_API_BASE}/search/gtdb"
            params = {"search": search_term, "page": 1, "itemsPerPage": 10,
                      "searchField": "gtdb_tax", "gtdbSpeciesRepOnly": True}

            response = requests.get(
                url,
                params=params,
                headers={"accept": "application/json"},
                timeout=30
            )
            response.raise_for_status()
            self._circuit_record_success("gtdb")

            data = response.json()
            rows = data.get("rows", [])
            if same_species:
                rows = rows_of_species(rows, species_name)

            if not rows:
                # Try without species prefix
                params["search"] = species_name
                response = requests.get(url, params=params, timeout=30)
                data = response.json()
                rows = data.get("rows", [])
                if same_species:
                    rows = rows_of_species(rows, species_name)

            # Find exact match with representative status
            for row in rows:
                if row.get("isGtdbSpeciesRep"):
                    accession = row.get("gid", "").removeprefix("RS_").removeprefix("GB_")
                    if accession:
                        return (accession, row)

            # Return first result if no exact rep found
            if rows:
                accession = rows[0].get("gid", "").removeprefix("RS_").removeprefix("GB_")
                if accession:
                    return (accession, rows[0])

            return None

        except (requests.exceptions.RequestException, json.JSONDecodeError,
                ValueError, KeyError, AttributeError) as e:
            if not self._circuit_is_open("gtdb"):
                logger.warning("GTDB API unreachable for '%s': %s", species_name, e)
            logger.debug("GTDB API traceback for '%s'", species_name, exc_info=True)
            self._circuit_record_failure("gtdb", "GTDB API", e)
            return None

    def fetch_ncbi_accession(self, taxid: int) -> Optional[Tuple[str, Dict[str, Any]]]:
        """
        Get NCBI RefSeq representative genome accession for a taxid.

        Args:
            taxid: NCBI taxonomy ID

        Returns:
            Tuple of (accession, metadata_dict) or None if not found
        """
        if self.offline_mode:
            logger.debug(f"Offline mode: skipping NCBI accession lookup for taxid {taxid}")
            return None
        if self._circuit_is_open("ncbi"):
            return None
        try:
            url = f"{NCBI_DATASETS_API}/genome/taxon/{taxid}"
            params = {
                "filters.reference_only": "true",
                "page_size": 5
            }
            headers = {"accept": "application/json"}

            response = requests.get(url, params=params, headers=headers, timeout=30)

            if response.status_code == 404:
                # Try without reference filter
                logger.info(f"No reference genome for taxid {taxid}, trying all assemblies...")
                params.pop("filters.reference_only")
                response = requests.get(url, params=params, headers=headers, timeout=30)

            if response.status_code == 404:
                self._circuit_record_success("ncbi")
                logger.info(f"No genome assemblies found at NCBI for taxid {taxid}")
                return None

            response.raise_for_status()
            self._circuit_record_success("ncbi")
            data = response.json()

            reports = data.get("reports", [])
            if not reports:
                logger.warning(f"NCBI returned empty results for taxid {taxid}")
                return None

            report = reports[0]
            accession = report.get("accession", "")
            if accession:
                return (accession, report)

            return None

        except (requests.exceptions.RequestException, json.JSONDecodeError,
                ValueError, KeyError, AttributeError) as e:
            if not self._circuit_is_open("ncbi"):
                logger.warning("NCBI API error for taxid %s: %s", taxid, e)
            logger.debug("NCBI API traceback for taxid %s", taxid, exc_info=True)
            self._circuit_record_failure("ncbi", "NCBI Datasets API", e)
            return None

    def download_genome(
        self,
        taxid: int,
        species_name: str,
        force: bool = False,
        kingdom: Optional[str] = None,
        gtdb_taxonomy: Optional[str] = None,
    ) -> Optional[Path]:
        """
        Download reference genome for a species.

        Routes to GTDB for bacteria/archaea, NCBI for other kingdoms.

        Args:
            taxid: NCBI taxonomy ID (or a synthetic pseudo-taxid for a
                name-only / GTDB-custom entry -- see _is_real_ncbi_taxid).
            species_name: Species name (the GTDB representative-genome lookup
                key; required for entries without a real NCBI taxid).
            force: Force re-download even if exists.
            kingdom: Optional kingdom hint (e.g. "Bacteria" for a GTDB database)
                so the kingdom does not have to be fetched from the NCBI API.
            gtdb_taxonomy: Optional GTDB taxonomy string; its domain is used as
                a kingdom hint when ``kingdom`` is not given.

        Returns:
            Path to downloaded FASTA file, or None on failure
        """
        if self.offline_mode:
            # In offline mode, return existing genome if available, otherwise refuse
            if self.has_genome(taxid):
                return self.get_genome_path(taxid)
            msg = "Offline mode -- use Import to add genomes"
            logger.warning(f"{msg} (taxid={taxid}, species={species_name})")
            self._last_errors[taxid] = msg
            return None

        # Check if already downloaded
        if not force and self.has_genome(taxid):
            logger.info(f"Genome already downloaded for taxid {taxid}")
            return self.get_genome_path(taxid)

        # Clear previous error for this taxid
        self._last_errors.pop(taxid, None)

        real_ncbi = _is_real_ncbi_taxid(taxid)

        # Determine kingdom to route to the correct source, preferring caller
        # hints so a live NCBI lookup is avoided when possible (offline / GTDB).
        kingdom = kingdom or _kingdom_from_gtdb_taxonomy(gtdb_taxonomy)
        if not kingdom and real_ncbi:
            kingdom = self.get_kingdom(taxid)
        if not kingdom and not real_ncbi:
            # Name-only / GTDB-custom entry (no real NCBI taxid): it is a
            # bacterium/archaeon by construction, so route to the name-based
            # GTDB representative-genome lookup rather than failing.
            kingdom = "Bacteria"
        if not kingdom:
            msg = f"Could not determine kingdom for taxid {taxid} (NCBI API may be unreachable)"
            logger.error(msg)
            self._last_errors[taxid] = msg
            # Still try NCBI directly
        logger.info(f"Downloading genome for {species_name} (taxid={taxid}, kingdom={kingdom})")

        # Viruses: use dedicated virus download path (NCBI genome API
        # does not index viral genomes - they are nucleotide records)
        if kingdom == "Viruses":
            fasta_path, virus_accession = self._download_virus_genome(
                taxid, species_name, query_taxid=taxid if real_ncbi else 0)
            if fasta_path:
                self._metadata[taxid] = GenomeMetadata(
                    taxid=taxid,
                    species_name=species_name,
                    accession=virus_accession or f"virus_taxid_{taxid}",
                    source="ncbi_virus",
                    kingdom="Viruses",
                    fasta_path=str(fasta_path),
                    file_size=fasta_path.stat().st_size if fasta_path.exists() else 0,
                )
                self._save_metadata()
                return fasta_path
            else:
                msg = f"Virus genome download failed for {species_name} (taxid={taxid})"
                logger.error(msg)
                self._last_errors[taxid] = msg
                return None

        accession = None
        metadata = {}
        source = "ncbi"

        if kingdom in ("Bacteria", "Archaea"):
            # Try GTDB first for bacteria/archaea
            logger.info(f"Querying GTDB API for {species_name}...")
            result = self.fetch_gtdb_accession(species_name)
            if result:
                accession, metadata = result
                source = "gtdb"
                logger.info(f"Found GTDB representative genome: {accession}")
            else:
                logger.info(f"No GTDB match found for {species_name}, trying NCBI...")

        if not accession and real_ncbi:
            # Fall back to NCBI (only meaningful with a real NCBI taxid)
            logger.info(f"Querying NCBI for taxid {taxid}...")
            result = self.fetch_ncbi_accession(taxid)
            if result:
                accession, metadata = result
                source = "ncbi"
                logger.info(f"Found NCBI RefSeq genome: {accession}")

        if not accession and real_ncbi:
            # REST API failed — try direct download by taxid via datasets CLI
            # (the CLI supports more taxa than the REST API, especially fungi)
            logger.info(f"No accession found via API, trying direct taxid download for {species_name}...")
            fasta_path, cli_accession = self._download_ncbi_genome_by_taxid(taxid, species_name)
            if fasta_path:
                self._metadata[taxid] = GenomeMetadata(
                    taxid=taxid,
                    species_name=species_name,
                    accession=cli_accession or f"taxid_{taxid}",
                    source="ncbi_cli",
                    kingdom=kingdom or "Unknown",
                    fasta_path=str(fasta_path),
                    file_size=fasta_path.stat().st_size if fasta_path.exists() else 0,
                )
                self._save_metadata()
                return fasta_path
            msg = f"No genome assembly found for {species_name} (taxid={taxid}) in GTDB or NCBI"
            logger.error(msg)
            self._last_errors[taxid] = msg
            return None

        # Download using NCBI datasets CLI
        fasta_path = self._download_ncbi_genome(accession, taxid)

        if fasta_path:
            # Save metadata
            self._metadata[taxid] = GenomeMetadata(
                taxid=taxid,
                species_name=species_name,
                accession=accession,
                source=source,
                kingdom=kingdom or "Unknown",
                fasta_path=str(fasta_path),
                file_size=fasta_path.stat().st_size if fasta_path.exists() else 0,
                gtdb_taxonomy=metadata.get("gtdbTaxonomy"),
                ncbi_taxonomy=metadata.get("ncbiTaxonomy") or metadata.get("organism", {}).get("organism_name"),
            )
            self._save_metadata()

            return fasta_path

        self._last_errors[taxid] = f"NCBI datasets download failed for accession {accession}"
        return None

    def _download_virus_genome(
        self, taxid: int, species_name: str,
        query_taxid: Optional[int] = None,
    ) -> Tuple[Optional[Path], Optional[str]]:
        """
        Download a viral genome using the NCBI datasets virus subcommand.

        The standard NCBI Datasets genome API does not index viral genomes.
        Viral reference sequences are nucleotide records, not genome assemblies.
        The datasets CLI provides a dedicated `download virus genome` command.

        Args:
            taxid: The taxid the genome is cached under (the output name).
            species_name: Species name (the fallback query, and for logging)
            query_taxid: The taxid NCBI is asked about (``genome_fetch_taxid``;
                a database graft id names another organism at NCBI). None
                asks ``taxid``; 0 makes no taxid attempt, only the name ones.

        Returns:
            Tuple of (path to FASTA, accession) or (None, None) on failure
        """
        if not shutil.which("datasets"):
            logger.error(
                "NCBI 'datasets' CLI not found. "
                "Install from: https://www.ncbi.nlm.nih.gov/datasets/docs/v2/download-and-install/"
            )
            return None, None

        output_file = self.genomes_dir / f"{taxid}.fasta"

        logger.info(
            f"Downloading virus genome for {species_name} "
            f"(taxid={taxid}) via datasets CLI..."
        )

        # The watchlist taxid is sometimes an old or no-rank node with no RefSeq
        # genome AT that taxid -- `datasets` then exits 0 with an EMPTY archive
        # (no genomic.fna). Fall back to the species name and progressively relax
        # the RefSeq / complete-only filters; the first attempt yielding a real
        # FASTA wins. (e.g. Poliovirus resolves by name+refseq+complete-only; RSV
        # only resolves by name with no filter, where its RefSeq lives under a
        # reclassified child taxon the parent-name+refseq query does not return.)
        query = taxid if query_taxid is None else query_taxid
        attempts = [
            (str(query) if query else "", ["--refseq", "--complete-only"]),
            (species_name, ["--refseq", "--complete-only"]),
            (species_name, ["--refseq"]),
            (species_name, []),
        ]
        tried = set()
        for taxon, flags in attempts:
            key = (taxon, tuple(flags))
            if not taxon or key in tried:
                continue
            tried.add(key)
            accession = self._try_virus_download(taxon, flags, output_file)
            if accession is not None:
                logger.info(
                    f"Downloaded virus genome to {output_file} "
                    f"(accession={accession or 'unknown'}, taxon='{taxon}', flags={flags})"
                )
                return output_file, accession

        msg = (
            f"No virus genome found for {species_name} (taxid={taxid}) via "
            f"datasets (tried the taxid and the species name)"
        )
        logger.error(msg)
        self._last_errors[taxid] = msg
        return None, None

    def _try_virus_download(self, taxon: str, extra_flags, output_file: Path):
        """Run one ``datasets download virus genome`` attempt for ``taxon``.

        Returns the accession string (``""`` if it could not be parsed) on
        success with a real FASTA written to ``output_file``, or ``None`` when
        the attempt produced no genome (non-zero exit, missing archive, or the
        exit-0 empty archive that ``datasets`` emits when nothing matches).
        """
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                zip_file = Path(tmpdir) / "virus_genome.zip"
                cmd = (
                    ["datasets", "download", "virus", "genome", "taxon", str(taxon)]
                    + list(extra_flags)
                    + ["--include", "genome", "--filename", str(zip_file)]
                )
                logger.debug(f"Running: {' '.join(cmd)}")
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                if result.returncode != 0 or not zip_file.exists():
                    logger.debug(
                        f"virus download attempt produced nothing "
                        f"(taxon='{taxon}', flags={extra_flags}): "
                        f"{(result.stderr or '').strip()[:200]}"
                    )
                    return None

                # Virus zips use a flat path: ncbi_dataset/data/genomic.fna
                with zipfile.ZipFile(zip_file, "r") as zf:
                    fasta_files = [
                        f for f in zf.namelist()
                        if f.endswith(".fna") or f.endswith(".fasta")
                    ]
                    if not fasta_files:
                        # exit-0 empty archive: no genome at this taxon/filter.
                        return None
                    # Written under a temporary name and renamed only when
                    # complete and valid (plan 4e, D4).
                    if not place_zip_member(zf, fasta_files[0], output_file,
                                            _validate_fasta):
                        logger.debug(
                            f"virus FASTA failed validation (taxon='{taxon}'); discarding"
                        )
                        return None
                return _extract_fasta_accession(output_file) or ""

        except subprocess.TimeoutExpired:
            logger.warning(f"virus download timed out (taxon='{taxon}', flags={extra_flags})")
            return None
        except (subprocess.CalledProcessError, FileNotFoundError, PermissionError,
                OSError, zipfile.BadZipFile) as e:
            logger.debug(f"virus download error (taxon='{taxon}'): {e}")
            return None

    def _download_ncbi_genome(self, accession: str, taxid: int) -> Optional[Path]:
        """
        Download genome from NCBI using datasets CLI.

        Args:
            accession: Genome accession (GCF_/GCA_)
            taxid: Taxonomy ID (for naming output)

        Returns:
            Path to FASTA file, or None on failure
        """
        # Check if datasets CLI is available
        if not shutil.which("datasets"):
            logger.error(
                "NCBI 'datasets' CLI not found. "
                "Install from: https://www.ncbi.nlm.nih.gov/datasets/docs/v2/download-and-install/"
            )
            return None

        output_file = self.genomes_dir / f"{taxid}.fasta"

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                zip_file = Path(tmpdir) / "genome.zip"

                # Download genome
                cmd = [
                    "datasets", "download", "genome", "accession",
                    accession,
                    "--include", "genome",
                    "--filename", str(zip_file)
                ]

                logger.info(f"Downloading genome from NCBI (accession: {accession})...")
                logger.debug(f"Running: {' '.join(cmd)}")
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=600  # 10 minute timeout
                )

                if result.returncode != 0:
                    logger.error(f"Download failed: {result.stderr}")
                    return None

                if not zip_file.exists():
                    logger.error("Downloaded file not found")
                    return None

                # Extract FASTA from zip
                with zipfile.ZipFile(zip_file, 'r') as zf:
                    # Find FASTA file in zip
                    fasta_files = [
                        f for f in zf.namelist()
                        if f.endswith('.fna') or f.endswith('.fasta')
                    ]

                    if not fasta_files:
                        logger.error("No FASTA file found in downloaded archive")
                        return None

                    # Written under a temporary name in the genomes folder
                    # and renamed only when complete and valid (plan 4e, D4).
                    if not place_zip_member(zf, fasta_files[0], output_file,
                                            _validate_fasta):
                        logger.error(f"Downloaded genome failed FASTA validation: {output_file}")
                        return None

                logger.info(f"Downloaded genome to {output_file}")
                return output_file

        except subprocess.TimeoutExpired:
            logger.error(f"Download timed out for {accession}")
            return None
        except (subprocess.CalledProcessError, FileNotFoundError, PermissionError,
                OSError, zipfile.BadZipFile) as e:
            logger.exception(f"Download failed for {accession}: {e}")
            return None

    def _download_ncbi_genome_by_taxid(
        self, taxid: int, species_name: str, cache_taxid: Optional[int] = None,
    ) -> Tuple[Optional[Path], Optional[str]]:
        """
        Download genome directly by taxid using datasets CLI.

        ``taxid`` is asked of NCBI; ``cache_taxid`` (default: the same) is the
        key the file is written under, so a database-keyed entry lands where
        every consumer looks for it.

        This bypasses the REST API accession lookup, which fails for some
        taxa (notably fungi). The datasets CLI supports downloading by
        taxid and handles reference genome selection internally.

        Args:
            taxid: NCBI taxonomy ID
            species_name: Species name (for logging)

        Returns:
            Tuple of (path to FASTA, accession) or (None, None) on failure
        """
        if not shutil.which("datasets"):
            logger.error("NCBI 'datasets' CLI not found.")
            return None, None

        # Every write in this method goes under the cache key, including the
        # two fallbacks below -- a genome under the fetch taxid is invisible to
        # `has_genome(db_taxid)` and is re-downloaded on every attempt.
        cache_key = cache_taxid or taxid
        output_file = self.genomes_dir / f"{cache_key}.fasta"

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                zip_file = Path(tmpdir) / "genome.zip"

                cmd = [
                    "datasets", "download", "genome", "taxon",
                    str(taxid),
                    "--reference",
                    # A taxon query matches descendants, so `--reference` alone
                    # can return a subspecies assembly for a species taxid. When
                    # nothing is registered at this exact node the command exits
                    # non-zero and the accession fallback below takes over.
                    "--tax-exact-match",
                    "--include", "genome",
                    "--filename", str(zip_file)
                ]

                logger.info(f"Downloading genome by taxid for {species_name} (taxid={taxid})...")
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=600
                )

                if result.returncode != 0 or not zip_file.exists():
                    # `datasets download genome ... --reference` exits non-zero
                    # when the taxon has no genome flagged as the reference (e.g.
                    # the Salmonella Typhi serovar taxid: 0 reference assemblies
                    # but hundreds of complete ones). Retrying WITHOUT --reference
                    # would pull every assembly for the taxon (thousands of them,
                    # which then times out), so resolve a single complete-assembly
                    # accession and fetch just that.
                    logger.info(
                        f"No reference genome for {species_name} (taxid={taxid}); "
                        "resolving a single complete-assembly accession..."
                    )
                    acc = self._resolve_assembly_accession(taxid)
                    if acc:
                        path = self._download_ncbi_genome(acc, cache_key)
                        if path:
                            return path, acc
                    logger.error(
                        f"No downloadable assembly found for {species_name} (taxid={taxid})"
                    )
                    return None, None

                with zipfile.ZipFile(zip_file, 'r') as zf:
                    fasta_files = [
                        f for f in zf.namelist()
                        if f.endswith('.fna') or f.endswith('.fasta')
                    ]

                    if not fasta_files:
                        # `datasets download ... --reference` exits 0 with an
                        # empty archive when the taxon has no genome flagged as
                        # the reference (e.g. the Salmonella Typhi serovar taxid:
                        # 0 reference assemblies but hundreds of complete ones).
                        # Resolve a concrete complete-assembly accession and
                        # fetch that instead of failing.
                        logger.info(
                            f"By-taxid archive for {species_name} (taxid={taxid}) "
                            "carried no genome; resolving a complete-assembly accession..."
                        )
                        acc = self._resolve_assembly_accession(taxid)
                        if acc:
                            path = self._download_ncbi_genome(acc, cache_key)
                            if path:
                                return path, acc
                        logger.error("No FASTA file found in downloaded archive")
                        return None, None

                    if not place_zip_member(zf, fasta_files[0], output_file,
                                            _validate_fasta):
                        logger.error(f"Downloaded genome failed FASTA validation: {output_file}")
                        return None, None

                accession = _extract_fasta_accession(output_file)
                logger.info(
                    f"Downloaded genome by taxid to {output_file} "
                    f"(accession={accession or 'unknown'})"
                )
                return output_file, accession

        except subprocess.TimeoutExpired:
            logger.error(f"Download timed out for taxid {taxid}")
            return None, None
        except (subprocess.CalledProcessError, FileNotFoundError, PermissionError,
                OSError, zipfile.BadZipFile) as e:
            logger.exception(f"Download by taxid failed for {taxid}: {e}")
            return None, None

    def _resolve_assembly_accession(self, taxon) -> Optional[str]:
        """Resolve a single genome assembly accession for ``taxon`` via summary.

        Preference order: the reference assembly, then any complete assembly,
        then any assembly. Used when a by-taxid download returns an exit-0 empty
        archive (no reference flagged) so a concrete accession can be fetched
        instead. Returns the accession string or ``None``.

        Every tier is tried against the exact taxon before the subtree is
        considered, because a taxon query matches descendants: taxon 263
        (*F. tularensis*) resolves under ``--reference`` to a *novicida*
        assembly, the most divergent member of the group, which would then be
        the reference every validation of that species is measured against.
        Falling back to the subtree is still better than returning no genome,
        but it is logged rather than done silently.
        """
        if not shutil.which("datasets"):
            return None
        tiers = (["--reference"], ["--assembly-level", "complete"], [])
        for exact in (True, False):
            for extra in tiers:
                cmd = [
                    "datasets", "summary", "genome", "taxon", str(taxon), "--limit", "1"
                ] + extra + (["--tax-exact-match"] if exact else [])
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    if result.returncode != 0:
                        continue
                    reports = (json.loads(result.stdout or "{}").get("reports") or [])
                    if not (reports and reports[0].get("accession")):
                        continue
                    if not exact:
                        organism = reports[0].get("organism", {}) or {}
                        logger.warning(
                            f"No assembly registered at taxon {taxon} itself; "
                            f"using {reports[0]['accession']} from the subtree "
                            f"({organism.get('organism_name', 'unknown organism')}, "
                            f"tax_id {organism.get('tax_id', '?')}). Validation "
                            f"will be measured against that organism."
                        )
                    return reports[0]["accession"]
                except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
                    logger.debug(
                        f"assembly accession resolve failed "
                        f"(taxon={taxon}, {extra}, exact={exact}): {e}")
                    continue
        return None

    def build_blast_db(self, taxid: int) -> bool:
        """
        Build BLAST database for a downloaded genome.

        Args:
            taxid: Taxonomy ID

        Returns:
            True if successful, False otherwise
        """
        ok, _reason = self._build_blast_db_with_reason(taxid)
        return ok

    def _blast_build_lock_for(self, taxid: int) -> threading.Lock:
        """Return the per-taxid BLAST-build lock, creating it on first use.

        The tiny critical section (dict get/set) is guarded by the master lock
        so concurrent callers share one lock object per taxid.
        """
        with self._blast_build_master_lock:
            lock = self._blast_build_locks.get(taxid)
            if lock is None:
                lock = threading.Lock()
                self._blast_build_locks[taxid] = lock
            return lock

    def _build_blast_db_with_reason(self, taxid: int):
        """Build the BLAST DB for ``taxid``; return ``(ok, reason_on_failure)``.

        ``reason`` is None on success and a short human-readable cause on
        failure (missing genome, makeblastdb absent, makeblastdb stderr, or the
        exception text) so callers can surface *why* a DB is missing instead of
        only a count.
        """
        genome_path = self.get_genome_path(taxid)
        if not genome_path:
            logger.error(f"No genome found for taxid {taxid}")
            return False, "no genome file on disk"

        # Check if makeblastdb is available
        if not shutil.which("makeblastdb"):
            logger.error("makeblastdb not found. Install BLAST+ toolkit.")
            return False, "makeblastdb not installed"

        output_db = self.blast_dir / f"{taxid}.fasta"

        # Serialise builds of THIS taxid across the auto-build-on-scan and the
        # explicit prep batch. Re-check inside the lock: if the other path
        # already produced the DB while we waited, treat it as success rather
        # than running a second makeblastdb on the same output.
        build_lock = self._blast_build_lock_for(taxid)
        with build_lock:
            if self.has_blast_db(taxid):
                if taxid in self._metadata and self._metadata[taxid].blast_db_path is None:
                    self._metadata[taxid].blast_db_path = str(output_db)
                    self._save_metadata()
                return True, None
            return self._run_makeblastdb(taxid, genome_path, output_db)

    def _run_makeblastdb(self, taxid: int, genome_path: "Path", output_db: "Path"):
        """Run makeblastdb for one taxid; return ``(ok, reason_on_failure)``.

        Caller holds the per-taxid build lock.
        """
        genome_size_mb = genome_path.stat().st_size / (1024 * 1024) if genome_path.exists() else 0

        # Check available disk space before building
        try:
            usage = shutil.disk_usage(str(self.blast_dir))
            free_gb = usage.free / (1024**3)
            if free_gb < 2.0:
                logger.warning(
                    f"Low disk space: {free_gb:.1f} GB free in {self.blast_dir}. "
                    "Minimum 2 GB recommended for BLAST DB builds."
                )
        except OSError as e:
            logger.debug(f"Could not check disk space: {e}")

        logger.info(f"Building BLAST database for taxid {taxid} (genome size: {genome_size_mb:.1f} MB)...")

        try:
            # Built in a hidden folder inside the BLAST folder and renamed
            # into place only when makeblastdb succeeded, so a failed or
            # interrupted build leaves no partial set (plan 4e, D4).
            with blast_build_folder(self.blast_dir, taxid) as build_folder:
                cmd = [
                    "makeblastdb",
                    "-in", str(genome_path),
                    "-dbtype", "nucl",
                    "-out", str(build_folder / output_db.name)
                ]

                logger.debug(f"Running: {' '.join(cmd)}")
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=300
                )

                if result.returncode != 0:
                    reason = (result.stderr or "").strip().splitlines()
                    reason = reason[-1] if reason else f"exit code {result.returncode}"
                    logger.error(f"makeblastdb failed for taxid {taxid}: {result.stderr}")
                    return False, reason

                if not install_blast_set(build_folder, output_db.name, self.blast_dir):
                    logger.error(f"makeblastdb wrote no database header for taxid {taxid}")
                    return False, "makeblastdb wrote no database header file"

            # Update metadata
            if taxid in self._metadata:
                self._metadata[taxid].blast_db_path = str(output_db)
                self._save_metadata()

            logger.info(f"Successfully built BLAST database: {output_db}")
            return True, None

        except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                FileNotFoundError, PermissionError, OSError) as e:
            logger.exception(f"Failed to build BLAST database: {e}")
            return False, str(e)

    def get_all_genomes(self) -> List[GenomeMetadata]:
        """Get list of all downloaded genomes, including on-disk orphans."""
        self._scan_existing_genomes()
        return list(self._metadata.values())

    def generate_pathogen_genomes_json(
        self,
        species: List[Dict[str, Any]],
        output_path: Optional[Path] = None,
    ) -> Optional[Path]:
        """
        Generate a pathogen_genomes.json file for nanometanf validation.

        Creates a JSON file mapping each database taxid the reads are
        extracted for to the reference genome they are checked against,
        suitable for passing to the nanometanf VALIDATION subworkflow.

        Args:
            species: One dict per watched entry, as
                ``get_validation_species_from_watchlist`` gives it: ``taxid``
                (the entry's NCBI or pseudo taxid), ``kraken_taxid`` (the
                database node the reads are extracted for, the JSON key) and
                ``genome_taxid`` (the taxid the entry's genome is cached
                under: its own database taxid, else its NCBI taxid; rule F4).
            output_path: Where to write the JSON file. Defaults to
                cache_dir/pathogen_genomes.json

        Returns:
            Path to the generated JSON file, or None if no genomes available
        """
        if output_path is None:
            output_path = self.cache_dir / "pathogen_genomes.json"

        # Built per entry, never through an NCBI taxid -> node map: entries
        # that share an NCBI taxid (the E. coli forks at 562, the B. mallei
        # and Brucella subspecies) collapsed to the last one, and the genome
        # was looked up by the NCBI taxid first, so a fork was checked against
        # the NCBI genome instead of its own (2026-12-13 rehearsal: 120 of 129
        # entries, E. coli never confirmation-tested). The genome is the one
        # the entry's genome is cached under, then the one cached under the
        # node (an entry with only a pseudo-taxid, 2026-08-18). When several
        # entries share a node, the node's own entry decides, since the reads
        # extracted are the node's.
        genome_mapping: Dict[str, str] = {}
        owner: Dict[str, bool] = {}
        for item in species or []:
            key_taxid = item.get("kraken_taxid") or item.get("taxid")
            if not key_taxid:
                continue
            key = str(key_taxid)
            own_node = str(item.get("genome_taxid") or "") == key
            if key in genome_mapping and (owner[key] or not own_node):
                continue
            genome_path = None
            for candidate in (item.get("genome_taxid"), key_taxid, item.get("taxid")):
                if not candidate:
                    continue
                path = self.get_genome_path(candidate)
                if path and path.exists():
                    genome_path = path
                    break
            if genome_path:
                genome_mapping[key] = str(genome_path)
                owner[key] = own_node

        if not genome_mapping:
            logger.warning("No downloaded genomes found for provided taxids")
            return None

        # Write JSON file
        try:
            with open(output_path, 'w') as f:
                json.dump(genome_mapping, f, indent=2)
            logger.info(
                f"Generated pathogen_genomes.json with {len(genome_mapping)} genomes at {output_path}"
            )
            return output_path
        except (PermissionError, OSError, TypeError, ValueError) as e:
            logger.exception(f"Failed to write pathogen_genomes.json: {e}")
            return None

    def get_all_genome_status(
        self,
        entries: List[Dict[str, Any]],
    ) -> Dict[int, Dict[str, bool]]:
        """
        Get per-entry status for genome and BLAST database availability.

        Args:
            entries: List of watchlist entry dicts with 'taxid' key.

        Returns:
            Dict mapping taxid to {"genome": bool, "blast_db": bool}.
        """
        status = {}
        for entry in entries:
            taxid = genome_cache_taxid(entry)
            if taxid:
                status[taxid] = {
                    "genome": self.has_genome(taxid),
                    "blast_db": self.has_blast_db(taxid),
                }
        return status

    def get_statistics(self) -> Dict[str, Any]:
        """Get download statistics."""
        total = len(self._metadata)
        # Count BLAST DBs by checking filesystem, not just metadata
        with_blast = sum(1 for taxid in self._metadata.keys() if self.has_blast_db(taxid))

        by_kingdom = {}
        by_source = {}
        total_size = 0

        for meta in self._metadata.values():
            by_kingdom[meta.kingdom] = by_kingdom.get(meta.kingdom, 0) + 1
            by_source[meta.source] = by_source.get(meta.source, 0) + 1
            total_size += meta.file_size

        return {
            "total_genomes": total,
            "with_blast_db": with_blast,
            "by_kingdom": by_kingdom,
            "by_source": by_source,
            "total_size_mb": round(total_size / (1024 * 1024), 2)
        }

    def build_missing_blast_dbs(self) -> int:
        """
        Build BLAST databases for all genomes that don't have them.

        This is a public method that can be called from the UI to
        build BLAST databases for all downloaded genomes.

        Returns:
            Number of BLAST databases built (newly). See
            ``build_missing_blast_dbs_detailed`` for the full breakdown.
        """
        return self.build_missing_blast_dbs_detailed()["built"]

    def build_missing_blast_dbs_detailed(
        self,
        retry: bool = True,
        taxids: Optional[Iterable[int]] = None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> Dict[str, Any]:
        """Build missing BLAST DBs and report an honest breakdown.

        Returns a dict ``{built, already_present, failed}`` where ``failed`` is a
        list of ``{taxid, species, reason}``. This explains the count the
        operator sees (e.g. "35 genomes, 22 BLAST DBs"): the gap is
        ``already_present`` (built on a prior run, correctly skipped) plus
        ``failed`` (genuine build errors, e.g. a bad FASTA or makeblastdb
        missing). With ``retry`` set, each failure is attempted once more before
        being recorded, since transient causes (brief disk pressure) often clear.

        ``taxids`` limits the work to those genomes (the switched-on
        watchlist's); None means every genome in the cache. ``cancelled`` is
        asked before each build: once it returns True no new build starts and
        ``not_attempted`` counts the databases left unbuilt.
        """
        report: Dict[str, Any] = {
            "built": 0, "already_present": 0, "failed": [], "not_attempted": 0,
        }
        wanted = None if taxids is None else set(taxids)
        genomes = [
            (taxid, meta) for taxid, meta in list(self._metadata.items())
            if wanted is None or taxid in wanted
        ]

        if not shutil.which("makeblastdb"):
            logger.error("makeblastdb not found. Install BLAST+ toolkit.")
            for taxid, meta in genomes:
                if Path(meta.fasta_path).exists():
                    report["failed"].append({
                        "taxid": taxid,
                        "species": getattr(meta, "species_name", ""),
                        "reason": "makeblastdb not installed",
                    })
            return report

        for taxid, meta in genomes:
            genome_path = Path(meta.fasta_path)
            if not genome_path.exists():
                continue

            if self.has_blast_db(taxid):
                report["already_present"] += 1
                continue

            if cancelled():
                report["not_attempted"] += 1
                continue

            logger.info(f"Building BLAST database for taxid {taxid} ({meta.species_name})")
            ok, reason = self._build_blast_db_with_reason(taxid)
            if not ok and retry:
                logger.info(f"Retrying BLAST DB build for taxid {taxid}")
                ok, reason = self._build_blast_db_with_reason(taxid)
            if ok:
                report["built"] += 1
            else:
                report["failed"].append({
                    "taxid": taxid,
                    "species": getattr(meta, "species_name", ""),
                    "reason": reason or "unknown error",
                })

        if report["built"]:
            logger.info(f"Built {report['built']} BLAST databases")
        if report["failed"]:
            logger.warning(
                "%d genome(s) still lack a BLAST DB after build: %s",
                len(report["failed"]),
                ", ".join(f"{f['taxid']} ({f['reason']})" for f in report["failed"]),
            )

        return report

    def blast_db_status(self, taxids: List[int]) -> Dict[str, List[int]]:
        """Return ``{present, missing}`` taxid lists for the given taxids.

        A taxid is ``missing`` when it has a downloaded genome but no BLAST DB --
        the exact condition that leaves BLAST validation empty while minimap2
        (which reads the FASTA directly) still works. Taxids without any genome
        are reported under ``no_genome`` so the caller can distinguish the two.
        """
        present: List[int] = []
        missing: List[int] = []
        no_genome: List[int] = []
        for taxid in taxids:
            if self.has_blast_db(taxid):
                present.append(taxid)
            elif self.get_genome_path(taxid):
                missing.append(taxid)
            else:
                no_genome.append(taxid)
        return {"present": present, "missing": missing, "no_genome": no_genome}

    def refresh_unknown_metadata(self) -> int:
        """
        Update metadata for entries that still show "Unknown" species names.

        This retroactively resolves species names for genomes that were
        previously added without proper NCBI lookup.

        Returns:
            Number of entries updated
        """
        updated = 0

        for taxid, meta in list(self._metadata.items()):
            # Check if species name needs resolution
            if meta.species_name.startswith("Unknown (taxid"):
                logger.info(f"Resolving unknown species for taxid {taxid}")

                species_name, kingdom = self._resolve_species_name(taxid)

                # Only update if we got a real name
                if not species_name.startswith("Unknown"):
                    meta.species_name = species_name
                    meta.kingdom = kingdom
                    updated += 1

        if updated > 0:
            self._save_metadata()
            logger.info(f"Updated {updated} genome metadata entries")

        return updated

    # ------------------------------------------------------------------
    # Batch / concurrent download methods
    # ------------------------------------------------------------------

    def get_kingdoms_batch(self, taxids: List[int]) -> Dict[int, str]:
        """
        Fetch kingdoms for multiple taxids in a single NCBI efetch request.

        The efetch API accepts comma-separated IDs, allowing one HTTP
        round-trip instead of N individual calls.

        Args:
            taxids: List of NCBI taxonomy IDs.

        Returns:
            Dict mapping taxid to kingdom string. Missing entries are
            omitted from the result.
        """
        if not taxids:
            return {}
        if self.offline_mode:
            logger.debug(f"Offline mode: skipping batch NCBI kingdom lookup for {len(taxids)} taxids")
            return {}

        results: Dict[int, str] = {}

        # Process in chunks of 200 to stay within URL length limits
        chunk_size = 200
        for i in range(0, len(taxids), chunk_size):
            chunk = taxids[i : i + chunk_size]

            if i > 0:
                time.sleep(0.5)  # rate-limit between chunks

            try:
                url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
                params = {
                    "db": "taxonomy",
                    "id": ",".join(str(t) for t in chunk),
                    "retmode": "xml",
                }

                response = requests.get(url, params=params, timeout=60)
                response.raise_for_status()

                root = ET.fromstring(response.text)

                for taxon_el in root.findall("Taxon"):
                    tid_text = taxon_el.findtext("TaxId")
                    if not tid_text:
                        continue
                    tid = int(tid_text)

                    # Parse superkingdom / kingdom from LineageEx
                    superkingdom = None
                    kingdom_name = None
                    lineage_ex = taxon_el.find("LineageEx")
                    if lineage_ex is not None:
                        for child in lineage_ex.findall("Taxon"):
                            rank = child.findtext("Rank", "")
                            name = child.findtext("ScientificName", "")
                            if rank == "superkingdom":
                                superkingdom = name
                            elif rank == "kingdom":
                                kingdom_name = name

                    if superkingdom:
                        if superkingdom == "Eukaryota" and kingdom_name == "Fungi":
                            results[tid] = "Fungi"
                        elif superkingdom in ("Bacteria", "Archaea", "Eukaryota", "Viruses"):
                            results[tid] = superkingdom
                        continue

                    # Fallback: Lineage text
                    lineage = taxon_el.findtext("Lineage", "")
                    if lineage:
                        parts = [p.strip() for p in lineage.split(";")]
                        for part in parts[:3]:
                            if part in ("Bacteria", "Archaea", "Eukaryota", "Viruses"):
                                results[tid] = part
                                break

            except (requests.exceptions.RequestException, ET.ParseError,
                    ValueError, KeyError) as e:
                logger.exception(f"Batch kingdom lookup failed for chunk starting at index {i}: {e}")

        logger.info(f"Batch kingdom lookup: resolved {len(results)}/{len(taxids)} taxids")
        return results

    def fetch_ncbi_accessions_batch(
        self, taxids: List[int]
    ) -> Dict[int, Tuple[str, Dict[str, Any]]]:
        """
        Fetch NCBI genome accessions for multiple taxids.

        Uses the NCBI Datasets API, querying in small groups to reduce
        the number of HTTP requests while staying within API limits.

        Args:
            taxids: List of NCBI taxonomy IDs.

        Returns:
            Dict mapping taxid to (accession, report_dict). Missing
            entries are omitted.
        """
        if not taxids:
            return {}
        if self.offline_mode:
            logger.debug(f"Offline mode: skipping batch NCBI accession lookup for {len(taxids)} taxids")
            return {}

        results: Dict[int, Tuple[str, Dict[str, Any]]] = {}

        # Query individually but with rate limiting -- the Datasets API
        # taxon endpoint accepts a single taxid per call.
        for idx, taxid in enumerate(taxids):
            if idx > 0:
                time.sleep(0.5)

            result = self.fetch_ncbi_accession(taxid)
            if result:
                results[taxid] = result

        logger.info(
            f"Batch NCBI accession lookup: found {len(results)}/{len(taxids)} accessions"
        )
        return results

    def download_genomes_batch(
        self,
        entries: List[Dict[str, Any]],
        max_workers: Optional[int] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        kingdom_hint: Optional[str] = None,
        cancelled: Callable[[], bool] = lambda: False,
        same_species: bool = True,
    ) -> Dict[int, Optional[Path]]:
        """
        Download genomes for multiple watchlist entries concurrently.

        Performs batch kingdom lookups first, then downloads genomes
        using a thread pool. This is substantially faster than
        sequential calls to download_genome() for large watchlists.

        Args:
            entries: List of dicts with 'taxid' and 'name' keys.
            max_workers: Maximum concurrent downloads. None (default)
                derives the size from os.cpu_count() via
                _default_download_workers() (network-bound, capped at 16).
            progress_callback: Optional callback(completed, total, name)
                invoked after each download finishes.
            cancelled: Asked before each fetch starts. Once it returns True
                no new fetch starts; fetches already in progress finish.
            same_species: Take a GTDB genome only when its species is the
                entry's (see fetch_gtdb_accession). A subspecies entry is
                therefore not given the species' representative; its own
                number is asked of NCBI instead, which is the closer
                reference.

        Returns:
            Dict mapping taxid to Path (success) or None (failure). A genome
            whose fetch never started because of a cancel has no key.
        """
        if max_workers is None:
            max_workers = _default_download_workers()
        if not entries:
            return {}

        # In offline mode, return only already-downloaded genomes
        if self.offline_mode:
            results: Dict[int, Optional[Path]] = {}
            for entry in entries:
                taxid = entry.get("taxid", 0)
                if not taxid:
                    continue
                if self.has_genome(taxid):
                    results[taxid] = self.get_genome_path(taxid)
                else:
                    msg = "Offline mode -- use Import to add genomes"
                    logger.warning(f"{msg} (taxid={taxid})")
                    self._last_errors[taxid] = msg
                    results[taxid] = None
            return results

        # Deduplicate and filter already-downloaded
        to_download: List[Dict[str, Any]] = []
        results: Dict[int, Optional[Path]] = {}

        for entry in entries:
            # Two different taxids, two different jobs: the genome is CACHED
            # under the database taxid every consumer looks up, and FETCHED
            # by a real NCBI taxid, which is the only kind a public database
            # can answer. Keying both on the watchlist entry taxid made
            # Bioshield downloads impossible -- NCBI cannot resolve a
            # synthetic id, and a success would have landed under a filename
            # nothing reads (2026-08-19).
            entry = normalise_download_entry(entry)
            if entry is None:
                continue
            taxid = entry["taxid"]
            if self.has_genome(taxid):
                results[taxid] = self.get_genome_path(taxid)
            else:
                to_download.append(entry)

        if not to_download:
            logger.info("All genomes already downloaded")
            return results
        if cancelled():
            return results

        total = len(to_download)
        logger.info(f"Batch download: {total} genomes to download")

        # Step 1: Batch kingdom lookup, asked by the taxid NCBI can answer
        # (a database graft id names another organism there) and read back
        # per entry by the same fetch taxid.
        fetch_taxids = list(dict.fromkeys(
            e["_fetch_taxid"] for e in to_download if e.get("_fetch_taxid")))
        kingdoms = self.get_kingdoms_batch(fetch_taxids)

        # Step 2: Group entries by download strategy
        virus_entries: List[Dict[str, Any]] = []
        bacteria_entries: List[Dict[str, Any]] = []
        other_entries: List[Dict[str, Any]] = []

        for entry in to_download:
            taxid = entry["taxid"]
            # Resolve kingdom without requiring a live NCBI lookup: the batch
            # probe, then the entry's own GTDB taxonomy, then a caller hint,
            # then default an entry with no NCBI identity (a name-only or
            # pseudo-taxid entry, or a database graft without taxid_ncbi) to
            # Bacteria so it takes the GTDB-by-name path instead of failing.
            fetch_taxid = entry.get("_fetch_taxid") or 0
            kingdom = (
                kingdoms.get(fetch_taxid)
                or _kingdom_from_gtdb_taxonomy(entry.get("gtdb_taxonomy"))
                or kingdom_hint
                or (None if fetch_taxid else "Bacteria")
            )
            entry["_kingdom"] = kingdom  # stash for worker
            if kingdom == "Viruses":
                virus_entries.append(entry)
            elif kingdom in ("Bacteria", "Archaea"):
                bacteria_entries.append(entry)
            else:
                other_entries.append(entry)

        # Step 3: Batch NCBI accession lookup for non-virus entries. Only real
        # NCBI taxids can be looked up by taxid; pseudo-taxids resolve by name.
        ncbi_lookup_taxids = [
            e["_fetch_taxid"]
            for e in other_entries
            if e.get("_kingdom") not in ("Bacteria", "Archaea")
            and e.get("_fetch_taxid")
        ]
        ncbi_accessions: Dict[int, Tuple[str, Dict[str, Any]]] = {}
        if ncbi_lookup_taxids and not cancelled():
            ncbi_accessions = self.fetch_ncbi_accessions_batch(ncbi_lookup_taxids)

        completed = 0
        lock = __import__("threading").Lock()
        not_started = object()

        def _download_single(entry: Dict[str, Any]) -> Tuple[int, Any]:
            """Worker function for a single genome download."""
            nonlocal completed
            taxid = entry["taxid"]
            # A cancel starts no new fetch; one already running finishes.
            if cancelled():
                return taxid, not_started
            name = entry.get("name", f"taxid {taxid}")
            kingdom = entry.get("_kingdom")

            self._last_errors.pop(taxid, None)

            path: Optional[Path] = None

            try:
                if kingdom == "Viruses":
                    virus_path, virus_accession = self._download_virus_genome(
                        taxid, name,
                        query_taxid=entry.get("_fetch_taxid") or 0)
                    if virus_path:
                        self._metadata[taxid] = GenomeMetadata(
                            taxid=taxid,
                            species_name=name,
                            accession=virus_accession or f"virus_taxid_{taxid}",
                            source="ncbi_virus",
                            kingdom="Viruses",
                            fasta_path=str(virus_path),
                            file_size=virus_path.stat().st_size if virus_path.exists() else 0,
                        )
                        path = virus_path
                else:
                    accession = None
                    meta_dict: Dict[str, Any] = {}
                    source = "ncbi"

                    # Bacteria/archaea: try GTDB first
                    if kingdom in ("Bacteria", "Archaea"):
                        gtdb_result = self.fetch_gtdb_accession(
                            name, same_species=same_species)
                        if gtdb_result:
                            accession, meta_dict = gtdb_result
                            source = "gtdb"

                    # Fallback to NCBI, asked by the taxid NCBI can answer.
                    fetch_taxid = entry.get("_fetch_taxid") or 0
                    if not accession and fetch_taxid:
                        if fetch_taxid in ncbi_accessions:
                            accession, meta_dict = ncbi_accessions[fetch_taxid]
                        else:
                            ncbi_result = self.fetch_ncbi_accession(fetch_taxid)
                            if ncbi_result:
                                accession, meta_dict = ncbi_result

                    if accession:
                        path = self._download_ncbi_genome(accession, taxid)
                        if path:
                            self._metadata[taxid] = GenomeMetadata(
                                taxid=taxid,
                                species_name=name,
                                accession=accession,
                                source=source,
                                kingdom=kingdom or "Unknown",
                                fasta_path=str(path),
                                file_size=path.stat().st_size if path.exists() else 0,
                                gtdb_taxonomy=meta_dict.get("gtdbTaxonomy"),
                                ncbi_taxonomy=(
                                    meta_dict.get("ncbiTaxonomy")
                                    or meta_dict.get("organism", {}).get("organism_name")
                                ),
                            )

                    # Fallback: download directly by taxid via CLI, again
                    # using the NCBI-resolvable id but writing under the
                    # cache taxid.
                    if not path and fetch_taxid:
                        logger.info(f"Trying direct taxid download for {name}...")
                        cli_path, cli_accession = self._download_ncbi_genome_by_taxid(
                            fetch_taxid, name, cache_taxid=taxid)
                        if cli_path:
                            self._metadata[taxid] = GenomeMetadata(
                                taxid=taxid,
                                species_name=name,
                                accession=cli_accession or f"taxid_{taxid}",
                                source="ncbi_cli",
                                kingdom=kingdom or "Unknown",
                                fasta_path=str(cli_path),
                                file_size=cli_path.stat().st_size if cli_path.exists() else 0,
                            )
                            path = cli_path
                        else:
                            msg = f"No genome assembly found for {name} (taxid={taxid})"
                            logger.warning(msg)
                            self._last_errors[taxid] = msg

                if not path and taxid not in self._last_errors:
                    self._last_errors[taxid] = f"Download failed for {name} (taxid={taxid})"

            except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                    FileNotFoundError, PermissionError, OSError,
                    requests.exceptions.RequestException, json.JSONDecodeError,
                    zipfile.BadZipFile, ValueError, KeyError, AttributeError) as e:
                # Worker is invoked from a ThreadPoolExecutor; the inner helpers
                # already catch their own narrow families, so anything reaching
                # here is one of: subprocess failure, network failure, JSON or
                # archive corruption, or a known data-shape error.
                logger.warning(
                    "Batch download failed for %s (taxid=%s): %s", name, taxid, e
                )
                logger.debug(
                    "Batch download traceback for %s (taxid=%s)",
                    name, taxid, exc_info=True,
                )
                self._last_errors[taxid] = str(e)

            with lock:
                completed += 1
                if progress_callback:
                    try:
                        progress_callback(completed, total, name)
                    except Exception:
                        # User-supplied callback may raise anything; isolate
                        # the batch loop from caller errors.
                        logger.exception(
                            f"Progress callback raised for taxid {taxid}"
                        )

            return taxid, path

        # Step 4: Run downloads concurrently
        all_entries = virus_entries + bacteria_entries + other_entries

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_download_single, entry): entry
                for entry in all_entries
            }
            for future in as_completed(futures):
                taxid, path = future.result()
                if path is not_started:
                    continue
                results[taxid] = path

        # Save metadata once at the end
        self._save_metadata()

        succeeded = sum(1 for p in results.values() if p is not None)
        logger.info(
            f"Batch download complete: {succeeded}/{total} succeeded"
        )
        return results

    def build_blast_dbs_batch(
        self, taxids: List[int], max_workers: Optional[int] = None,
        on_progress=None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> int:
        """
        Build BLAST databases for multiple genomes concurrently.

        Args:
            taxids: List of taxonomy IDs to build databases for.
            max_workers: Maximum concurrent makeblastdb processes. None
                (default) derives the size from os.cpu_count() via
                _default_blast_build_workers() (CPU-bound, half cpus,
                capped at 8).
            on_progress: Optional ``cb(done, total, taxid)`` per completed
                build, so a GUI caller can show per-item progress (the
                batch used to be a silent plateau at 90%; round-2 audit).
                Callback failures never fail the build.
            cancelled: Asked before each build starts. Once it returns True
                no new build starts; builds in progress finish or time out.

        Returns:
            Number of databases successfully built.
        """
        if max_workers is None:
            max_workers = _default_blast_build_workers()
        if not shutil.which("makeblastdb"):
            logger.error("makeblastdb not found. Install BLAST+ toolkit.")
            return 0

        # Filter to taxids that have genomes but no BLAST DB
        to_build = [
            t for t in taxids
            if self.has_genome(t) and not self.has_blast_db(t)
        ]

        if not to_build:
            logger.info("All BLAST databases already built")
            return 0

        logger.info(f"Building {len(to_build)} BLAST databases (workers={max_workers})")
        built = 0

        def _build_one(taxid: int) -> Optional[bool]:
            # A cancel starts no new build (None); one running finishes.
            return None if cancelled() else self.build_blast_db(taxid)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_build_one, taxid): taxid
                for taxid in to_build
            }
            done = 0
            for future in as_completed(futures):
                taxid = futures[future]
                try:
                    outcome = future.result()
                    if outcome is None:
                        continue
                    if outcome:
                        built += 1
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                        FileNotFoundError, PermissionError, OSError) as e:
                    logger.exception(f"BLAST DB build failed for taxid {taxid}: {e}")
                done += 1
                if on_progress is not None:
                    try:
                        on_progress(done, len(to_build), taxid)
                    except Exception:
                        logger.debug("BLAST build progress callback failed",
                                     exc_info=True)

        logger.info(f"Built {built}/{len(to_build)} BLAST databases")
        return built

    def delete_genome(self, taxid: int) -> bool:
        """
        Delete a downloaded genome and its BLAST database.

        Args:
            taxid: Taxonomy ID

        Returns:
            True if deleted, False otherwise
        """
        if not self._delete_files(taxid):
            return False
        self._forget([taxid])
        logger.info(f"Deleted genome for taxid {taxid}")
        return True

    def _blast_files(self) -> Dict[str, List[Path]]:
        """The BLAST folder's files by database name ("<taxid>.fasta"), read
        in one listing."""
        found: Dict[str, List[Path]] = {}
        if not self.blast_dir.is_dir():
            return found
        with os.scandir(self.blast_dir) as entries:
            for entry in entries:
                base, dot, _ext = entry.name.rpartition(".")
                if dot and not entry.is_dir(follow_symlinks=False):
                    found.setdefault(base, []).append(Path(entry.path))
        return found

    def _delete_files(self, taxid: int,
                      blast_files: Optional[Dict[str, List[Path]]] = None
                      ) -> bool:
        """Remove a genome's FASTA and every file of its BLAST database
        (makeblastdb writes .nhr/.nin/.nsq and, from BLAST+ 2.10,
        .ndb/.njs/.not/.ntf/.nto, and .nos/.nog with parsed ids, all named
        "<taxid>.fasta.<ext>"). ``blast_files`` is ``_blast_files()`` when
        many genomes are deleted at once. True when nothing of it is left."""
        try:
            genome_path = self.get_genome_path(taxid)
            if genome_path and genome_path.exists():
                genome_path.unlink()
            files = (self._blast_files() if blast_files is None
                     else blast_files).get(f"{int(taxid)}.fasta", [])
            for db_file in files:
                db_file.unlink(missing_ok=True)
            return True
        except (FileNotFoundError, PermissionError, OSError) as e:
            logger.exception(f"Failed to delete genome for taxid {taxid}: {e}")
            return False

    def _forget(self, taxids: Iterable[int]) -> None:
        """Remove ``taxids`` from the metadata, here and in the file, with
        one save."""
        for taxid in taxids:
            self._metadata.pop(taxid, None)
            self._removed.add(taxid)
        self._save_metadata()

    def delete_all_genomes(self) -> int:
        """
        Delete all downloaded genomes and their BLAST databases.

        The files go one genome at a time; the metadata is saved once (each
        save is a locked read-merge-write with fsync).

        Returns:
            Number of genomes deleted.
        """
        taxids = list(self._metadata.keys())
        blast_files = self._blast_files()
        deleted = [taxid for taxid in taxids
                   if self._delete_files(taxid, blast_files)]
        if deleted:
            self._forget(deleted)
        logger.info(f"Deleted {len(deleted)}/{len(taxids)} genomes")
        return len(deleted)

    def import_genomes_from_directory(
        self, source_dir: str, cancelled: Callable[[], bool] = lambda: False,
    ) -> Tuple[int, List[Dict[str, str]]]:
        """
        Import genome FASTA files from a local directory.

        Files named ``{taxid}.fasta`` (or ``.fna``, ``.fa``, optionally gzipped)
        are automatically recognized. Other filenames are returned for the caller
        to map manually.

        Args:
            source_dir: Path to directory containing FASTA files.
            cancelled: Asked before each file (and before each BLAST build
                that follows); once it returns True no further file is
                imported. A file already copied is kept.

        Returns:
            Tuple of (number imported, list of unrecognized file dicts).
            Each unrecognized dict has keys ``filename`` and ``path``.
        """
        src = Path(source_dir)
        if not src.is_dir():
            raise ValueError(f"Source directory does not exist: {source_dir}")

        imported = 0
        unrecognized: List[Dict[str, str]] = []

        for fpath in sorted(src.iterdir()):
            if not fpath.is_file():
                continue
            taxid = _fasta_file_taxid(fpath)
            if taxid is False:
                continue            # not a FASTA file
            if taxid is None:
                unrecognized.append({
                    "filename": fpath.name,
                    "path": str(fpath),
                })
                continue
            if cancelled():
                break
            self._import_fasta_as(fpath, self.genomes_dir / fpath.name, taxid)
            imported += 1
            logger.info(f"Imported genome: {fpath.name} (taxid {taxid})")

        if imported > 0:
            self._save_metadata()
            # Build BLAST databases for newly imported genomes
            self._build_missing_blast_dbs(cancelled)

        logger.info(
            f"Imported {imported} genome(s), "
            f"{len(unrecognized)} unrecognized file(s)"
        )
        return imported, unrecognized

    def _import_fasta_as(self, src: Path, dst: Path, taxid: int) -> None:
        """Copy ``src`` to ``dst`` (written under a temporary name first)
        and record it as a manual import of ``taxid``."""
        if not dst.exists():
            place_copy(src, dst)
        species_name, kingdom = self._resolve_species_name(taxid)
        self._metadata[taxid] = GenomeMetadata(
            taxid=taxid,
            species_name=species_name,
            accession="manual_import",
            source="manual",
            kingdom=kingdom,
            fasta_path=str(dst),
            file_size=dst.stat().st_size,
            is_representative=False,
        )

    def import_genomes_from_archive(
        self, archive_path: str, cancelled: Callable[[], bool] = lambda: False,
    ) -> Tuple[int, List[Dict[str, str]]]:
        """
        Import genome FASTA files from a ``.tar.gz``, ``.tgz``, ``.tar`` or
        ``.zip`` archive.

        Extracts to a temporary directory (``extract_genome_archive``) and
        delegates to ``import_genomes_from_directory``. The unrecognised
        files' paths are gone when this returns: a caller that maps them
        extracts the archive itself into a folder it keeps.

        Returns:
            Tuple of (number imported, list of unrecognized file dicts).
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = extract_genome_archive(archive_path, Path(tmpdir))
            return self.import_genomes_from_directory(str(folder), cancelled)

    def import_genome_with_taxid(self, fasta_path: str, taxid: int) -> bool:
        """
        Import a single genome file with an explicit taxid mapping.

        Used by the UI when a user manually maps an unrecognized filename
        to a taxid.

        Args:
            fasta_path: Path to the FASTA file.
            taxid: NCBI taxonomy ID to assign.

        Returns:
            True if the import succeeded.
        """
        src = Path(fasta_path)
        if not src.exists():
            logger.error(f"FASTA file not found: {fasta_path}")
            return False

        # Copy with taxid-based naming
        suffix = ".fasta.gz" if src.name.endswith(".gz") else ".fasta"
        self._import_fasta_as(src, self.genomes_dir / f"{taxid}{suffix}", taxid)
        self._save_metadata()

        # Build BLAST DB
        self.build_blast_db(taxid)
        logger.info(f"Imported genome {src.name} as taxid {taxid}")
        return True


#: The FASTA suffixes an import recognises (each optionally gzipped).
FASTA_SUFFIXES = (".fasta", ".fna", ".fa")
#: The archive names an import accepts.
ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".tar", ".zip")


def _fasta_file_taxid(path: Path):
    """The taxid a FASTA file's name states (``<taxid>.fasta`` and the like,
    optionally gzipped), None for a FASTA file named otherwise, False for a
    file that is not FASTA."""
    name = path.name.lower()
    check = name[:-3] if name.endswith(".gz") else name
    if Path(check).suffix not in FASTA_SUFFIXES:
        return False
    try:
        return int(Path(check).stem)
    except ValueError:
        return None


def is_genome_archive_name(name: str) -> bool:
    """Whether ``name`` ends with an archive suffix an import accepts."""
    return name.lower().endswith(ARCHIVE_SUFFIXES)


def extract_genome_archive(archive_path: str, dest: Path) -> Path:
    """Extract a ``.tar.gz``, ``.tgz``, ``.tar`` or ``.zip`` archive into
    ``dest`` and return the folder holding its files: the archive's single
    top-level folder when it has one, else ``dest``. A tar archive is
    extracted with the ``data`` filter where Python has it (no absolute
    names, no links out of ``dest``)."""
    archive = Path(archive_path)
    if not archive.is_file():
        raise ValueError(f"Archive not found: {archive_path}")
    name = archive.name.lower()
    dest.mkdir(parents=True, exist_ok=True)
    if name.endswith((".tar.gz", ".tgz", ".tar")):
        import tarfile as _tarfile
        with _tarfile.open(str(archive), "r:*") as tar:
            if hasattr(_tarfile, "data_filter"):
                tar.extractall(path=str(dest), filter="data")
            else:  # pragma: no cover - Python without extraction filters
                tar.extractall(path=str(dest))
    elif name.endswith(".zip"):
        with zipfile.ZipFile(str(archive), "r") as zf:
            zf.extractall(str(dest))
    else:
        raise ValueError(
            f"Unsupported archive format: {archive.name}. "
            "Use .tar.gz, .tgz, .tar or .zip."
        )
    entries = list(dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest


# Module-level singleton instance with thread-safe initialization and
# reinitialization. Mirrors the locking pattern in
# core/watchlist/watchlist_manager.py:1572-1579 so the two singletons
# behave consistently under Dash's threaded Flask worker model.
_genome_manager: Optional[GenomeDownloadManager] = None
_gm_lock = threading.Lock()


def get_genome_manager(
    cache_dir: Optional[str] = None,
    offline_mode: Optional[bool] = None,
) -> GenomeDownloadManager:
    """
    Get the GenomeDownloadManager instance.

    Args:
        cache_dir: Optional cache directory. If provided and different from
                   current manager's cache_dir, a new instance is created.
                   Defaults to ~/.nanometa if not specified.
        offline_mode: If provided, update the instance's offline_mode flag.

    Returns:
        GenomeDownloadManager instance
    """
    global _genome_manager

    # Normalize cache_dir for comparison
    if cache_dir:
        normalized_cache = Path(cache_dir).expanduser().resolve()
    else:
        normalized_cache = None

    # First-time creation -- double-checked locking so the global is
    # only ever assigned by one thread; concurrent first callers
    # otherwise overwrite each other and orphan in-flight downloads.
    if _genome_manager is None:
        with _gm_lock:
            if _genome_manager is None:
                _genome_manager = GenomeDownloadManager(
                    cache_dir=cache_dir,
                    offline_mode=bool(offline_mode) if offline_mode is not None else False,
                )

    # Reinitialize-on-cache-dir-change and offline_mode toggle both
    # mutate _genome_manager; serialize them under the same lock so a
    # caller observing the new instance also sees the offline_mode
    # update consistently.
    if cache_dir is not None or offline_mode is not None:
        with _gm_lock:
            if cache_dir is not None and normalized_cache is not None:
                current_cache = _genome_manager.cache_dir
                if normalized_cache != current_cache:
                    logger.debug(
                        f"Reinitializing genome manager with new cache_dir: {cache_dir}"
                    )
                    _genome_manager = GenomeDownloadManager(
                        cache_dir=cache_dir,
                        offline_mode=(
                            bool(offline_mode)
                            if offline_mode is not None
                            else _genome_manager.offline_mode
                        ),
                    )

            if (
                offline_mode is not None
                and _genome_manager.offline_mode != offline_mode
            ):
                _genome_manager.offline_mode = offline_mode
                logger.info(
                    f"Genome manager offline_mode updated to {offline_mode}"
                )

    return _genome_manager
