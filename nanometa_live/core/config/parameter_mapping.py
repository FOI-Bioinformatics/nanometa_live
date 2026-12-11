"""
Parameter mapping between Nanometa Live and nanometanf.

This module provides functions to convert Nanometa Live configuration parameters
to nanometanf pipeline parameters and Nextflow configuration.

Supported processing modes (set via config["processing_mode"]):
- 'batch': Process existing files. Emits `--input <samplesheet.csv>` by
  default, or `--input_dir <dir>` when config["use_input_dir_mode"] is
  true. `batch` + `sample_handling == "by_barcode"` with no supplied
  samplesheet also auto-enables `--input_dir` so nanometanf's
  INPUT_SCANNER handles layout discovery (Scenario E).
- 'realtime': Live watchPath monitoring via `--realtime_mode true`
  and `--nanopore_output_dir <dir>`.

Callers may also pre-supply `config["input"]` with a path to an existing
samplesheet; it is honoured verbatim and no samplesheet is auto-generated.

The emitted params are validated at the end of create_nextflow_params
to reject mutually exclusive input sources (input, input_dir,
nanopore_output_dir) before the pipeline starts.
"""

import os
import glob
import csv
import json
import math
import platform
import re
import logging
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List

from nanometa_live.core.config.config_loader import default_config
from nanometa_live.core.watchlist.service import ensure_manager_loaded
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.core.utils.genome_manager import get_genome_manager


def validate_sample_handling_layout(sample_handling: str, input_dir: str) -> None:
    """
    Validate that `sample_handling` matches the actual directory layout.

    The `per_file` and `single_sample` modes expect FASTQ files directly in
    `input_dir`; the `by_barcode` mode expects `barcode*` subdirectories. A
    common misconfiguration is selecting `per_file` but pointing at a barcoded
    layout: the pipeline then groups per-file samples into a single sample by
    filename stem, silently discarding barcode identity.

    Args:
        sample_handling: One of 'per_file', 'single_sample', 'by_barcode'.
        input_dir: Path to the Nanopore output directory.

    Raises:
        ValueError: If the layout contradicts the declared handling mode.
    """
    if not os.path.isdir(input_dir):
        # Other code paths already raise a clearer error for a missing input
        # directory; don't double-warn here.
        return

    # Use the canonical per-sample-subdir detector. Catches Turex/,
    # Zymo/, and other custom-named pool directories in addition to
    # the conventional barcode<NN> layout.
    from nanometa_live.core.utils.auto_detect import find_sample_subdirs
    has_sample_subdirs = bool(find_sample_subdirs(input_dir))

    if sample_handling in ("per_file", "single_sample") and has_sample_subdirs:
        raise ValueError(
            f"sample_handling={sample_handling!r} but {input_dir!r} contains "
            f"per-sample subdirectories with FASTQ files. This is almost "
            f"always a misconfiguration: either set sample_handling="
            f"'by_barcode' to keep them as separate samples, or point "
            f"nanopore_output_directory at a flat directory of FASTQ files."
        )


# nanometanf's schema enum for minimap2_preset. The GUI no longer offers
# anything outside it (an "sr" amplicon option was removed 2026-08-17: the
# pipeline rejects it at launch, so the choice was a silent no-op), but old
# saved configs may still carry "sr"; unknown values are coerced to the
# nanopore default with a warning so those configs remain launchable.
_VALID_MINIMAP2_PRESETS = ("map-ont", "map-pb", "map-hifi")


def _coerce_minimap2_preset(value: Any) -> str:
    preset = str(value or "map-ont")
    if preset not in _VALID_MINIMAP2_PRESETS:
        logging.warning(
            "minimap2_preset %r is not accepted by nanometanf %s; using map-ont",
            preset, _VALID_MINIMAP2_PRESETS,
        )
        return "map-ont"
    return preset


def _max_length_params(config: Dict[str, Any]) -> Dict[str, int]:
    """The optional upper length bound, for chopper and filtlong alike.

    Empty, None, 0 or unparsable means no limit, and the keys are omitted so
    the pipeline keeps its null default; fastp has no equivalent (its
    max_len1 trims rather than drops) and is deliberately not given one.
    """
    try:
        max_length = int(config.get("chopper_maxlength") or 0)
    except (TypeError, ValueError):
        return {}
    if max_length < 1:
        return {}
    return {"chopper_maxlength": max_length, "filtlong_max_length": max_length}


def _coerce_quality(value: Any, key: str, default: int = 10) -> int:
    """Clamp a mean-quality floor to nanometanf's schema range of 0-50.

    The value used to pass through untouched, so a YAML string or a float
    reached the params file as-is and nf-schema refused the launch.
    """
    try:
        quality = int(float(value))
    except (TypeError, ValueError):
        return default
    if quality < 0 or quality > 50:
        clamped = min(50, max(0, quality))
        logging.warning(
            "%s=%r is outside nanometanf's schema range 0-50; using %d",
            key, value, clamped,
        )
        return clamped
    return quality


def _or_default(value: Any, default: Any) -> Any:
    """``value``, or ``default`` when it is missing (None or an empty text).

    A 0 is kept: nanometanf's schema takes an assembly depth floor of 0 and
    a re-assembly interval of 0 ("0 disables" the periodic re-assemblies; the
    final attempt at session end still runs), which ``or <default>`` had
    replaced by 30 and 10 (plan 4b, C2).
    """
    return default if value is None or value == "" else value


def _coerce_min_length(value: Any, key: str, default: int = 1000) -> int:
    """Clamp a QC minimum-length filter to nanometanf's schema floor of 1.

    Older configs (and a since-corrected GUI tooltip) used 0 to mean
    "disable"; nf-schema sets ``minimum: 1`` on both length filters, so a 0
    fails validation at launch. 1 is the working "off" value -- no nanopore
    read is shorter.
    """
    try:
        length = int(value)
    except (TypeError, ValueError):
        return default
    if length < 1:
        logging.warning(
            "%s=%r is below nanometanf's schema minimum of 1; using 1 "
            "(disables the length filter)", key, value,
        )
        return 1
    return length


def _coerce_blast_evalue(value: Any, default: float = 1e-10) -> float:
    """A zero/negative e-value only fails deep inside blastn after QC and
    Kraken2 already ran; reject it at mapping time instead."""
    try:
        evalue = float(value)
    except (TypeError, ValueError):
        logging.warning("e_val_cutoff %r is not numeric; using %g", value, default)
        return default
    if evalue <= 0:
        logging.warning("e_val_cutoff %g is not positive; using %g", evalue, default)
        return default
    return evalue


def format_duration(seconds: int) -> str:
    """
    Convert seconds to Nextflow duration string.

    Args:
        seconds: Duration in seconds

    Returns:
        Nextflow duration string (e.g., "15s", "1m", "2h")

    Examples:
        >>> format_duration(15)
        '15s'
        >>> format_duration(90)
        '1m'
        >>> format_duration(3600)
        '1h'
    """
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        minutes = seconds // 60
        return f"{minutes}m"
    else:
        hours = seconds // 3600
        return f"{hours}h"


def get_validation_species_from_watchlist(
    config: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Get enabled species for validation from the Watchlist system.

    Returns species with their mapped Kraken2 taxids and available genome paths.

    Args:
        config: Application configuration dict

    Returns:
        Tuple of (species_list, genome_paths):
        - species_list: List of dicts with 'taxid', 'kraken_taxid', 'name'
        - genome_paths: List of paths to downloaded genome FASTA files
    """
    try:
        # The live watchlist: the service's, or in a process without one
        # the project's state file (never the configuration's block).
        ensure_manager_loaded(config)
        manager = get_watchlist_manager()

        # Get genome manager
        genome_manager = get_genome_manager()

        # Get enabled entries (returns dict of taxid -> WatchlistEntry)
        entries_dict = manager.get_active_entries()
        if not entries_dict:
            logging.debug("No enabled watchlist entries found")
            return [], []

        entries = list(entries_dict.values())

        # Try to get taxid mapping collection (NCBI -> Kraken2 database mapping)
        mapping_collection = None
        try:
            from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
            mapping_collection = get_mapping_collection()
            if mapping_collection:
                logging.debug(
                    f"Using taxid mapping collection with {len(mapping_collection.mappings)} mappings"
                )
        except (ImportError, AttributeError, FileNotFoundError) as e:
            logging.debug(f"No taxid mapping collection available: {e}")

        species_list = []
        genome_paths = []
        # Track entries whose Kraken2 taxid fell back to the raw NCBI taxid
        # because nothing mapped them. On a GTDB/custom-taxid database (where the
        # NCBI taxid is absent), read extraction by that taxid yields ZERO reads
        # and validation silently produces nothing -- the failure mode found
        # auditing a custom-taxid DB. We surface it as a warning below.
        unmapped_names = []

        for entry in entries:
            ncbi_taxid = getattr(entry, 'taxid', 0)
            if not ncbi_taxid:
                continue

            # Resolve the Kraken2 database taxid. An explicit per-entry
            # db_taxid (operator-set, e.g. for a GTDB/custom DB) wins outright,
            # so the operator does not have to run "Scan Database"; otherwise
            # fall back to the auto-mapping collection, then to the NCBI taxid.
            kraken_taxid = ncbi_taxid  # Default to NCBI taxid
            mapped = False
            explicit_db_taxid = getattr(entry, 'db_taxid', None)
            if explicit_db_taxid:
                kraken_taxid = explicit_db_taxid
                mapped = True
                logging.debug(
                    f"Using explicit db_taxid {explicit_db_taxid} for "
                    f"{getattr(entry, 'name', '')}"
                )
            elif mapping_collection:
                db_taxid = mapping_collection.get_db_taxid(ncbi_taxid)
                if db_taxid:
                    kraken_taxid = db_taxid
                    mapped = True
                    logging.debug(
                        f"Mapped NCBI {ncbi_taxid} -> Kraken2 {db_taxid} for {getattr(entry, 'name', '')}"
                    )

            if not mapped:
                unmapped_names.append(getattr(entry, 'name', '') or str(ncbi_taxid))

            species_info = {
                'taxid': ncbi_taxid,
                'kraken_taxid': kraken_taxid,
                'name': getattr(entry, 'name', ''),
            }
            species_list.append(species_info)

            # Look the genome up by the taxid the READS are extracted for.
            # The pipeline extracts and names outputs by kraken_taxid, and the
            # genome cache is keyed the same way, so on a custom/GTDB database
            # -- where an entry with no NCBI identity carries a synthetic
            # pseudo-taxid -- keying this lookup on ncbi_taxid found nothing
            # and the launch disabled validation with "no pathogen genomes
            # downloaded", even with the genome sitting in the cache
            # (2026-08-18 Bioshield exercise run). Fall back to the NCBI taxid
            # for the ordinary case where a genome was cached under it.
            genome_path = genome_manager.get_genome_path(kraken_taxid)
            if not genome_path and kraken_taxid != ncbi_taxid:
                genome_path = genome_manager.get_genome_path(ncbi_taxid)
            if genome_path:
                genome_paths.append(str(genome_path))

        logging.info(
            f"Found {len(species_list)} enabled watchlist species, "
            f"{len(genome_paths)} with downloaded genomes"
        )

        # Warn loudly when validation taxids fell back to raw NCBI taxids: on a
        # custom/GTDB database this silently extracts 0 reads. Distinguish "never
        # scanned" (no mapping at all) from "scanned but these did not map".
        if unmapped_names:
            preview = ", ".join(unmapped_names[:5]) + (
                f" (+{len(unmapped_names) - 5} more)" if len(unmapped_names) > 5 else "")
            if mapping_collection is None:
                logging.warning(
                    "No Kraken2 taxid mapping has been generated for this database, "
                    "so validation will use raw NCBI taxids (%d species: %s). If this "
                    "is a GTDB or custom database whose taxids differ from NCBI, read "
                    "extraction will find ZERO reads and validation will produce "
                    "nothing. Run 'Scan Database' / 'Verify Taxonomy IDs' in the "
                    "Watchlist & Preparation tab before starting.",
                    len(unmapped_names), preview,
                )
            else:
                logging.warning(
                    "%d watchlist species could not be mapped to this Kraken2 "
                    "database (%s); validation will fall back to their NCBI taxids "
                    "and may find no reads if the database does not contain them.",
                    len(unmapped_names), preview,
                )

        return species_list, genome_paths

    except (ImportError, AttributeError) as e:
        logging.warning(f"Watchlist subsystem unavailable: {e}")
        return [], []
    except (FileNotFoundError, PermissionError, OSError) as e:
        logging.warning(f"Failed to read watchlist data: {e}")
        return [], []
    except (ValueError, KeyError, TypeError) as e:
        logging.warning(f"Failed to parse watchlist entries: {e}")
        return [], []


def get_validation_species(config: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """
    Get species taxids for BLAST validation.

    Uses the Watchlist system to retrieve enabled species for validation.

    Args:
        config: Application configuration dict

    Returns:
        Tuple of (taxid_list, genome_paths):
        - taxid_list: List of taxid strings for validation
        - genome_paths: List of paths to genome FASTA files
    """
    species_list, genome_paths = get_validation_species_from_watchlist(config)

    if species_list:
        # Use kraken_taxid for pipeline (mapped to database)
        taxids = [str(s['kraken_taxid']) for s in species_list if s.get('kraken_taxid')]
        return taxids, genome_paths

    return [], []


def generate_samplesheet(
    input_dir: str,
    output_path: str,
    sample_handling: str = "single_sample",
    sample_name: str = "sample"
) -> str:
    """
    Generate a samplesheet CSV from existing FASTQ files.

    This function scans a directory for FASTQ files and creates a samplesheet
    in the format required by nanometanf (sample, fastq columns).

    Args:
        input_dir: Directory containing FASTQ files
        output_path: Path to write the samplesheet CSV
        sample_handling: How to handle files:
            - "single_sample": All files belong to one sample (use sample_name)
            - "per_file": Each file is a separate sample (name derived from filename)
            - "by_barcode": Files organized in barcode subdirectories
        sample_name: Name to use when sample_handling is "single_sample"

    Returns:
        Path to the generated samplesheet

    Note:
        - For single_sample mode, all files get the same sample name (grouped together)
        - For per_file mode, sample names are derived from filenames
        - For by_barcode mode, sample names are the barcode directory names
    """
    rows = []

    if sample_handling == "by_barcode":
        # "by_barcode" really means "subdirectory-per-sample". Use the
        # canonical helper so conventional barcode<NN> directories AND
        # custom-named per-sample subdirectories (e.g. Turex/, Zymo/,
        # operator-named pools) both produce a valid samplesheet.
        from nanometa_live.core.utils.auto_detect import find_sample_subdirs
        sample_dirs = find_sample_subdirs(input_dir)
        # Also include unclassified reads if present, even if empty.
        unclassified_dir = Path(input_dir) / "unclassified"
        if unclassified_dir.is_dir() and unclassified_dir not in sample_dirs:
            sample_dirs.append(unclassified_dir)
        if not sample_dirs:
            raise ValueError(
                f"No per-sample subdirectories found in {input_dir!r}. "
                f"by_barcode mode expects each sample in its own "
                f"subdirectory (conventional 'barcode01', 'barcode02', "
                f"... or any folder name with FASTQ files inside). "
                f"If your input is a flat directory of FASTQ files, "
                f"switch 'Sample handling' to 'single_sample' or "
                f"'per_file' in the Configuration tab."
            )

        for sample_dir in sample_dirs:
            sample_name = sample_dir.name
            fastq_files = sorted(
                list(sample_dir.glob("*.fastq*")) + list(sample_dir.glob("*.fq*"))
            )
            for fastq_file in fastq_files:
                rows.append([sample_name, str(fastq_file.resolve())])

        if not rows:
            raise ValueError(
                f"Found per-sample subdirectories under {input_dir!r} but "
                f"none contain FASTQ files (matching '*.fastq*' or "
                f"'*.fq*'). Wait for the sequencer to deliver reads, or "
                f"check that 'Nanopore Sequence Data Folder (input)' in "
                f"the Configuration tab points at the correct path."
            )

    else:
        # Direct FASTQ files in directory
        fastq_files = glob.glob(os.path.join(input_dir, "*.fastq*"))
        fastq_files.sort()

        if not fastq_files:
            raise ValueError(
                f"No FASTQ files found in {input_dir!r} (looked for "
                f"'*.fastq*'). Wait for the sequencer to deliver reads, "
                f"or check that 'Nanopore output directory' in the "
                f"Configuration tab points at the correct path."
            )

        seen_names: Dict[str, int] = {}
        for fastq_file in fastq_files:
            if sample_handling == "single_sample":
                # All files belong to one sample
                rows.append([sample_name, str(Path(fastq_file).resolve())])
            else:
                # per_file mode: each file is a separate sample
                basename = os.path.basename(fastq_file)
                file_sample_name = basename
                for ext in ['.fastq.gz', '.fq.gz', '.fastq', '.fq']:
                    if file_sample_name.endswith(ext):
                        file_sample_name = file_sample_name[:-len(ext)]
                        break
                # Clean sample name. Sanitisation maps every non-word char to '_',
                # so distinct files (e.g. 'a-1.fastq' and 'a.1.fastq') can collapse
                # to the same name. In per_file mode each file must stay its own
                # sample, so disambiguate a repeated name with a numeric suffix.
                file_sample_name = re.sub(r'[^\w]', '_', file_sample_name)
                count = seen_names.get(file_sample_name, 0) + 1
                seen_names[file_sample_name] = count
                if count > 1:
                    file_sample_name = f"{file_sample_name}_{count}"
                rows.append([file_sample_name, str(Path(fastq_file).resolve())])

    # Write samplesheet
    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['sample', 'fastq'])
        writer.writerows(rows)

    # Count unique samples
    unique_samples = len(set(row[0] for row in rows))
    logging.info(
        f"Generated samplesheet: {len(rows)} files, {unique_samples} sample(s) at {output_path}"
    )
    return output_path


_INPUT_SOURCE_KEYS = (
    "input",
    "input_dir",
    "nanopore_output_dir",
)


def _validate_single_input_source(params: Dict[str, Any]) -> None:
    """
    Verify that exactly one nanometanf input-source parameter is populated.

    nanometanf treats the input-source keys as mutually exclusive. Setting
    more than one results in an opaque "Multiple input modes detected"
    error at Nextflow start; setting none means INPUT_SCANNER has nothing
    to scan. Detecting both conditions in Python yields a precise,
    actionable error before the pipeline launches.

    Args:
        params: Dictionary of nanometanf parameters about to be passed to
            Nextflow.

    Raises:
        ValueError: If zero or multiple input-source keys are populated.
    """
    populated = [key for key in _INPUT_SOURCE_KEYS if params.get(key)]

    if not populated:
        raise ValueError(
            "No input source is configured (no input mode set). "
            "In the Configuration tab, set either 'Nanopore Output "
            "Directory' (for live runs and directory scans) or "
            "'Samplesheet' (for batch processing) before clicking "
            f"Start. Internal keys: {list(_INPUT_SOURCE_KEYS)}."
        )

    if len(populated) > 1:
        raise ValueError(
            "Multiple input modes are configured at once: "
            f"{populated}. The pipeline needs exactly one. In the "
            "Configuration tab, clear all input fields except the one "
            "you intend to use, then click Start again."
        )


def _generate_pathogen_genomes_json(config: Dict[str, Any], main_dir: str):
    """Generate ``validation/pathogen_genomes.json`` from downloaded genomes.

    Returns the JSON path, or ``None`` when no genomes are available. The
    caller gates on ``blast_validation`` and ``has_species`` before calling.
    Uses NCBI taxids for genome-file lookup and Kraken taxids as JSON keys so
    GTDB databases stay compatible.
    """
    from nanometa_live.core.utils.paths import NanometaPaths
    genome_cache_dir = config.get("genome_cache_dir") or str(
        NanometaPaths.from_config(config).data_dir
    )
    logging.debug(f"Using genome cache directory for validation: {genome_cache_dir}")
    genome_manager = get_genome_manager(cache_dir=genome_cache_dir)

    try:
        stats = genome_manager.get_statistics()
        logging.debug(f"Genome manager stats: {stats}")
    except (FileNotFoundError, PermissionError, OSError) as e:
        logging.debug(f"Could not read genome cache: {e}")
    except AttributeError as e:
        logging.debug(f"Genome manager missing get_statistics: {e}")

    # Build NCBI taxid -> Kraken taxid mapping (for GTDB database compatibility).
    species_list_full, _ = get_validation_species_from_watchlist(config)
    ncbi_to_kraken_mapping = {}
    ncbi_taxids = []
    for species in species_list_full:
        ncbi_taxid = species.get('taxid', 0)
        kraken_taxid = species.get('kraken_taxid', ncbi_taxid)
        if ncbi_taxid:
            ncbi_taxids.append(ncbi_taxid)
            if kraken_taxid and kraken_taxid != ncbi_taxid:
                ncbi_to_kraken_mapping[ncbi_taxid] = kraken_taxid
                logging.debug(
                    f"Taxid mapping: NCBI {ncbi_taxid} -> Kraken2 db {kraken_taxid}"
                )

    # Both guards must look in the taxid space the GENOMES are keyed by. A
    # watchlist entry with no NCBI identity (every bacterial Bioshield agent)
    # carries a pseudo-taxid, while its genome is cached under the database
    # taxid the reads are extracted for -- so passing ncbi_taxids made
    # blast_db_status report "no genome" for all 129 entries, which is neither
    # the bucket the builder builds from nor the one it warns about. Measured
    # on the real watchlist: pseudo taxids -> no_genome 129/129; db taxids ->
    # present 2, no_genome 127. The whole set reached the pipeline with no
    # BLAST database and no diagnostic (2026-08-19 multi-pathogen exercise).
    genome_taxids = _genome_lookup_taxids(species_list_full)
    _warn_on_reference_mismatch(genome_manager, genome_taxids, species_list_full)
    _ensure_blast_dbs_for_validation(genome_manager, genome_taxids)

    # Write to pipeline_input/, NOT validation/. validation/ is both a
    # detect/archive subdir (BackendManager.RESULT_SUBDIRS) and a nanometanf
    # publishDir: when the operator picks "Move existing & start fresh" the
    # whole validation/ tree is moved into _archive_<ts>/, stranding this
    # launch input and producing a "No such file or directory:
    # .../validation/pathogen_genomes.json" crash. pipeline_input/ is outside
    # both, so the absolute path passed to --pathogen_genomes stays valid
    # across archive/rerun.
    json_output_path = os.path.join(main_dir, "pipeline_input", "pathogen_genomes.json")
    os.makedirs(os.path.dirname(json_output_path), exist_ok=True)
    logging.debug(f"Generating pathogen_genomes.json at {json_output_path}")
    if ncbi_to_kraken_mapping:
        logging.debug(f"Applying taxid mapping for {len(ncbi_to_kraken_mapping)} species")

    pathogen_genomes_path = genome_manager.generate_pathogen_genomes_json(
        ncbi_taxids,
        output_path=json_output_path,
        taxid_mapping=ncbi_to_kraken_mapping if ncbi_to_kraken_mapping else None,
    )

    _write_validation_taxon_names(species_list_full, main_dir)

    _log_pathogen_genomes_result(pathogen_genomes_path)
    return pathogen_genomes_path


def _write_validation_taxon_names(species_list_full, main_dir):
    """Write an authoritative ``{kraken_taxid: species_name}`` map from the
    watchlist to ``pipeline_input/validation_taxon_names.json``.

    The pipeline aggregator uses this as the primary species-name source so the
    published validation_results.json is deterministically named, independent of
    which per-batch Kraken2 reports happen to reach the realtime aggregator.
    """
    try:
        names = {
            str(s["kraken_taxid"]): s["name"]
            for s in species_list_full
            if s.get("kraken_taxid") and s.get("name")
        }
        if names:
            names_path = os.path.join(main_dir, "pipeline_input", "validation_taxon_names.json")
            with open(names_path, "w") as fh:
                json.dump(names, fh, indent=2)
            logging.debug(f"Wrote {len(names)} validation taxon names to {names_path}")
    except (OSError, TypeError, ValueError) as e:
        logging.debug(f"Could not write validation_taxon_names.json: {e}")


def _genome_lookup_taxids(species_list):
    """Taxids under which the validation genomes are actually cached.

    Mirrors the resolution order in ``get_validation_species_from_watchlist``:
    the Kraken2/database taxid when it differs from the entry taxid (the
    GTDB/flextaxd case, where the entry carries only a pseudo-taxid),
    otherwise the entry's own NCBI taxid. Order-preserving and deduplicated.
    """
    out = []
    for species in species_list or []:
        taxid = species.get("taxid") or 0
        kraken_taxid = species.get("kraken_taxid") or taxid
        chosen = kraken_taxid or taxid
        if chosen and chosen not in out:
            out.append(chosen)
    return out


def _ensure_blast_dbs_for_validation(genome_manager, genome_taxids):
    """Build any missing BLAST DB for a validation taxid before launch.

    ``genome_taxids`` must be the taxids the GENOMES are cached under (see
    :func:`_genome_lookup_taxids`) -- not the watchlist entry taxids, which
    are pseudo-taxids for every entry with no NCBI identity.

    BLAST validation needs a built database; minimap2 reads the FASTA directly.
    A genome present without its BLAST DB therefore yields minimap2 hits but an
    empty BLAST result -- the exact symptom an operator reported. Build the DB
    for every validation taxid that has a genome but no DB; warn (do not fail)
    for any that still lack one so the run proceeds with minimap2.
    """
    if not genome_taxids:
        return
    try:
        status = genome_manager.blast_db_status(genome_taxids)
    except (AttributeError, OSError) as e:
        logging.debug(f"Could not check BLAST DB status: {e}")
        return
    for taxid in status.get("missing", []):
        logging.info("Building missing BLAST DB for validation taxid %s", taxid)
        genome_manager.build_blast_db(taxid)
    # Re-check; anything still missing will have no BLAST results this run.
    still = genome_manager.blast_db_status(genome_taxids)
    if still.get("missing"):
        logging.warning(
            "BLAST DB still missing for taxid(s) %s after build; BLAST "
            "validation will be empty for them (minimap2 still runs).",
            ", ".join(str(t) for t in still["missing"]),
        )


def _warn_on_reference_mismatch(genome_manager, genome_taxids, species_list_full):
    """Warn if a registered reference genome's organism does not match the
    watchlist species for its taxid.

    A wrong-genome registration would let an identity-only CONFIRMED be
    attributed to the wrong organism, so surface it as a warning.
    """
    from nanometa_live.core.parsers.validation_guards import check_reference_organism
    # Key the expected-name map by the taxid the GENOME is cached under, the
    # same space this loop iterates. Keying it by the entry taxid returned ""
    # for every Bioshield agent, and check_reference_organism treats an empty
    # expected name as "cannot tell" -- so a wrong reference genome passed in
    # silence even once the loop could see it (2026-08-19).
    name_by_taxid = {}
    for s in species_list_full or []:
        taxid = s.get('taxid') or 0
        key = s.get('kraken_taxid') or taxid
        if key:
            name_by_taxid.setdefault(key, s.get('name', ''))
    for taxid in genome_taxids:
        has_g = genome_manager.has_genome(taxid)
        logging.debug(f"Taxid {taxid} has_genome={has_g}")
        if not has_g:
            continue
        gpath = genome_manager.get_genome_path(taxid)
        if not gpath:
            continue
        warn = check_reference_organism(gpath, name_by_taxid.get(taxid, ''))
        if warn:
            logging.warning("Validation reference mismatch (taxid %s): %s",
                            taxid, warn)


def _log_pathogen_genomes_result(pathogen_genomes_path):
    """Log the outcome of pathogen_genomes.json generation."""
    if pathogen_genomes_path is None:
        logging.warning(
            "No downloaded genomes found for enabled watchlist species. "
            "Download genomes using the Watchlist & Preparation tab to enable validation."
        )
        return

    logging.info(f"Generated pathogen_genomes.json at {pathogen_genomes_path}")
    try:
        import json
        with open(pathogen_genomes_path, 'r') as f:
            content = json.load(f)
        logging.debug(f"pathogen_genomes.json contains {len(content)} entries")
    except (FileNotFoundError, PermissionError, OSError) as e:
        logging.debug(f"Could not read pathogen_genomes.json: {e}")
    except json.JSONDecodeError as e:
        logging.debug(f"Malformed pathogen_genomes.json: {e}")


def _resolve_kraken2_memory_mapping(config: Dict[str, Any]) -> bool:
    """Pick kraken2_memory_mapping: explicit config value wins, else True.

    True everywhere, ARM included. This function used to default False on
    ARM, but the branch was dead code -- ``create_default_config`` wrote
    ``kraken_memory_mapping: True`` into every config, so the "explicit
    override" always won (the ``min_perc_identity`` pattern). That accident
    was also the right answer: the 2026-08-18 release check ran 51 tasks
    with ``--memory-mapping`` under Rosetta on an ARM Mac with zero
    SIGSEGVs, and nanometanf's KRAKEN2 processes drop the flag on retry if
    it ever does fault. Defaulting False would cost a full private
    database load per task (and per batch in realtime mode).

    The default is gone from ``create_default_config``; only an operator
    who deliberately sets the key reaches the override branch now.
    """
    if "kraken_memory_mapping" in config:
        return bool(config["kraken_memory_mapping"])
    return True


# Headroom above hash.k2d in the Kraken2 memory request ("DB size + 4 GB",
# nanometanf's own rule of thumb). The readiness checker uses the same
# figure for the no-mmap case, where this is the private allocation.
KRAKEN2_REQUEST_HEADROOM_GB = 4


def _resolve_kraken2_memory_gb(config: Dict[str, Any]) -> Optional[int]:
    """Size the Kraken2 memory request from the actual database.

    nanometanf's default (12 GB) is sized for MiniKraken and its
    modules.config says operators "MUST raise this" for bigger databases --
    but the GUI knows the database path, so it can do that for them:
    ``hash.k2d`` size + 4 GB headroom, floored at nanometanf's default.
    An explicit ``kraken2_memory_gb`` in the config wins. Returns ``None``
    (omit the param, let the pipeline default apply) when the database is
    not measurable -- guessing here would just move the OOM.
    """
    explicit = config.get("kraken2_memory_gb")
    if explicit:
        try:
            return int(explicit)
        except (TypeError, ValueError):
            logging.warning(
                "Ignoring non-numeric kraken2_memory_gb: %r", explicit
            )
    db_path = config.get("kraken_db") or ""
    if not db_path:
        return None
    try:
        hash_bytes = (Path(db_path) / "hash.k2d").stat().st_size
    except OSError:
        return None
    gib = hash_bytes / (1024 ** 3)
    return max(12, math.ceil(gib) + KRAKEN2_REQUEST_HEADROOM_GB)


def _host_memory_bytes() -> Optional[int]:
    try:
        import psutil
        return int(psutil.virtual_memory().total)
    except Exception:  # psutil is a hard dependency, but never let sizing crash a launch
        return None


def _hash_bytes(db_path: str) -> Optional[int]:
    try:
        return (Path(db_path) / "hash.k2d").stat().st_size
    except OSError:
        return None


KRAKEN2_TASK_MEMORY_FLOOR_GB = 4
_PAGE_CACHE_SHARE = 0.6
# What the pipeline may request for one task on this machine: total RAM
# less what the OS, the Nextflow JVM and the dashboard need. Below the
# floor the headroom is not taken -- a 6 GB machine gets 4 GB, not 3.
HOST_MEMORY_HEADROOM_GB = 2
MAX_MEMORY_FLOOR_GB = 4


def _resolve_max_memory_gb(config: Dict[str, Any]) -> Optional[int]:
    """The per-task memory ceiling for this host, or None to leave it to
    the pipeline.

    nanometanf caps every request at ``resourceLimits.memory``, which its
    base config raises to the Kraken2 request so a PlusPFP operator's
    explicit size is honoured -- and which therefore also rises above the
    laptop's RAM when the GUI sizes that request from a database larger
    than the machine. Nextflow's local executor refuses a task whose
    request exceeds physical memory and aborts the run with "Process
    requirement exceeds available memory", a message the dashboard's log
    scanner did not recognise (field audit 2026-10-28, H1). Sending the
    host's own ceiling makes the pipeline clamp to it instead: with memory
    mapping the classifier then runs from the page cache, and the no-mmap
    retry -- which doubles its request -- is clamped rather than aborted.
    An explicit ``max_memory`` in the config wins (an integer is GB, a
    Nextflow memory string such as ``'24.GB'`` travels verbatim).
    """
    explicit = config.get("max_memory")
    if explicit not in (None, ""):
        try:
            return int(explicit)
        except (TypeError, ValueError):
            if isinstance(explicit, str) and explicit.strip():
                return explicit.strip()  # type: ignore[return-value]
            logging.warning("Ignoring non-numeric max_memory: %r", explicit)
    host = _host_memory_bytes()
    if not host:
        return None
    total_gb = host / (1024 ** 3)
    return max(MAX_MEMORY_FLOOR_GB, math.floor(total_gb) - HOST_MEMORY_HEADROOM_GB)


def resource_ceiling_params(config: Dict[str, Any]) -> Dict[str, Any]:
    """``max_cpus`` / ``max_memory`` exactly as the main launch sends them.

    The Configuration tab's CPU Cores field is nanometanf's per-task
    ceiling, omitted when empty so the pipeline default or platform profile
    applies (audit round 5, A9). The memory ceiling is the host's own, so a
    request sized above the laptop is clamped by the pipeline instead of
    aborting the run (see ``_resolve_max_memory_gb``). The on-demand
    validation launch sends the same pair: without it BLAST and minimap2
    asked ``8.GB * attempt`` under the pipeline's 16 GB default and an 8 GB
    laptop aborted where the main run had been clamped (audit 2026-11-06,
    finding 32).
    """
    params: Dict[str, Any] = {}
    max_cpus = config.get("max_cpus")
    if max_cpus not in (None, ""):
        params["max_cpus"] = int(max_cpus)
    max_memory = _resolve_max_memory_gb(config)
    if max_memory is not None:
        params["max_memory"] = (
            max_memory if isinstance(max_memory, str) else f"{int(max_memory)}.GB"
        )
    return params


def _resolve_kraken2_task_memory_gb(config: Dict[str, Any]) -> Optional[int]:
    """Per-task reservation under memory mapping, or None to keep the full size.

    With memory mapping the database lives in the shared page cache and a
    classifier task's own memory is small, so reserving the database size per
    task makes the local executor run one task at a time on laptop RAM. The
    floor is sent only when the database fits comfortably in the cache
    (under _PAGE_CACHE_SHARE of RAM): forks over a database larger than that
    thrash the cache, and the full reservation, which serialises them, is the
    safer default. An explicit kraken2_task_memory_gb wins.
    """
    explicit = config.get("kraken2_task_memory_gb")
    if explicit:
        try:
            return int(explicit)
        except (TypeError, ValueError):
            logging.warning("Ignoring non-numeric kraken2_task_memory_gb: %r", explicit)
    if not _resolve_kraken2_memory_mapping(config):
        return None
    hash_bytes = _hash_bytes(config.get("kraken_db") or "")
    host = _host_memory_bytes()
    if hash_bytes is None or not host:
        return None
    if hash_bytes > _PAGE_CACHE_SHARE * host:
        return None
    return KRAKEN2_TASK_MEMORY_FLOOR_GB


def _validation_params(config: Dict[str, Any], run_validation_enabled: bool,
                       blast_validation_enabled: bool) -> Dict[str, Any]:
    """Validation-subworkflow parameters, with launch-time coercions.

    One threshold, one key: this read ``min_perc_identity`` first as a
    back-compat shim whose comment claimed "New configs only carry the
    latter" -- but create_default_config wrote min_perc_identity into every
    config and no widget could change it, so the legacy key was always
    present and always won. Lowering the GUI control to catch a divergent
    strain left BLAST filtering at 90 and said nothing. nf-schema types
    blast_perc_identity as integer; a typed decimal (92.5) passed local
    validation and failed at launch.

    ``min_reads_for_validation`` (default 10) is a CUMULATIVE reporting
    threshold applied in the GUI/aggregation layer and is deliberately NOT
    forwarded to nanometanf's per-batch pre-extraction gate
    (``min_batch_reads_for_validation``): gating per batch on a cumulative
    value would skip an organism that accumulates slowly (e.g. 8 reads/batch
    x 18 batches = 144) but never crosses the floor within a single batch,
    producing a false negative. The pipeline's per-batch gate stays at its
    safe default of 1, results-identical to extracting every taxid.
    """
    # Every fallback below must equal default_config(): load_config merges the
    # defaults on read, so a divergent literal here only surfaces for a config
    # built in code or one predating the key -- and then it silently changes
    # the run. validation_method fell back to "blast" against a default of
    # "minimap2" (a 5-10x slower method the operator did not choose) and
    # e_val_cutoff to 1e-10 against 0.01, two orders of magnitude stricter,
    # which drops true hits from confirmation testing (audit 2026-11-06,
    # finding 20).
    defaults = default_config()
    return {
        "run_validation": run_validation_enabled,
        "validation_method": config.get(
            "validation_method", defaults["validation_method"]),
        "blast_evalue": _coerce_blast_evalue(
            config.get("e_val_cutoff", defaults["e_val_cutoff"])),
        "blast_perc_identity": int(round(float(
            config.get("validation_identity_threshold", 90)
        ))),
        "validation_hit_rate_threshold": config.get(
            "validation_hit_rate_threshold",
            defaults["validation_hit_rate_threshold"]),
        "validation_identity_threshold": config.get(
            "validation_identity_threshold",
            defaults["validation_identity_threshold"]),
        "minimap2_preset": _coerce_minimap2_preset(config.get("minimap2_preset")),
        "minimap2_min_mapq": config.get(
            "minimap2_min_mapq", defaults["minimap2_min_mapq"]),
        # Consensus sequence generation (amplicon-focused). Off unless the
        # operator enables it; only meaningful when validation runs.
        "generate_consensus": (
            config.get("generate_consensus", False) and run_validation_enabled
        ),
        "consensus_min_depth": config.get(
            "consensus_min_depth", defaults.get("consensus_min_depth", 10)),
        # Legacy parameter (deprecated; nanometanf maps to run_validation)
        "blast_validation": blast_validation_enabled,
    }


def confirmation_params(config: Dict[str, Any]) -> Dict[str, Any]:
    """The settings the pipeline's validation tasks take, as the main launch
    sends them for ``config``: thresholds, e-value, identity, preset, MAPQ and
    the consensus. Each is an input of a task, so an on-demand validation has
    to send the same values with the same types (``confirmation_settings``).
    Which method is run is the operator's choice there, and is left out.
    """
    params = _validation_params(config, True, True)
    for key in ("run_validation", "blast_validation", "validation_method"):
        del params[key]
    return params


def _build_base_params(config: Dict[str, Any], main_dir: str, kraken_db: str,
                       analysis_name: str, run_validation_enabled: bool,
                       blast_validation_enabled: bool,
                       kraken2_memory_mapping: bool) -> Dict[str, Any]:
    """Assemble the mode-independent nanometanf parameter dictionary."""
    return {
        "outdir": main_dir,

        # Kraken2 classification
        "kraken2_db": kraken_db,
        "kraken2_memory_mapping": kraken2_memory_mapping,

        # Save reads assignment and classified FASTQs (required for validation):
        # save_reads_assignment gives per-read Kraken2 output (which reads map to
        # which taxid); save_output_fastqs gives the classified reads to BLAST.
        # A config asking for them explicitly gets them too: the on-demand
        # check reads exactly these files (audit 2026-11-06, finding 4).
        "save_reads_assignment": bool(
            run_validation_enabled or config.get("save_reads_assignment", False)),
        "save_output_fastqs": bool(
            run_validation_enabled or config.get("save_output_fastqs", False)),

        # Validation parameters - nanometanf VALIDATION subworkflow
        **_validation_params(config, run_validation_enabled, blast_validation_enabled),

        # QC settings
        "qc_tool": config.get("qc_tool", "chopper"),
        "skip_fastp": False,
        "skip_nanoplot": config.get("skip_nanoplot", False),

        # Assembly (experimental nanometanf step). The assembler value is
        # schema-validated upstream (enum flye/miniasm), so coerce unknowns
        # rather than failing the launch.
        "enable_assembly": bool(config.get("enable_assembly", False)),
        "assembler": (config.get("assembler")
                      if config.get("assembler") in ("flye", "miniasm")
                      else "flye"),
        "assembly_scope": (config.get("assembly_scope")
                           if config.get("assembly_scope") in
                           ("metagenome", "targeted", "both")
                           else "metagenome"),
        "assembly_min_depth": float(_or_default(config.get("assembly_min_depth"), 30)),
        "assembly_allow_low_depth": bool(config.get("assembly_allow_low_depth", False)),
        "assembly_batch_interval": int(_or_default(config.get("assembly_batch_interval"), 10)),

        # Read-filter overrides surfaced by the Configuration tab's Advanced
        # Settings -> Read Filtering and Validation card. Defaults match
        # nanometanf's pipeline-side defaults. See
        # docs/audit-2026-04-29-short-amplicons.md for rationale.
        # One read filter, whichever QC tool runs: the chopper_* keys are
        # the operator's minimum length and mean quality, and fastp reads
        # its own parameter names for the same two floors. Until 2026-09-02
        # a fastp run received no filter at all (fastp's 15 bp default) and
        # the Read Filtering card changed nothing for it.
        "chopper_minlength": _coerce_min_length(
            config.get("chopper_minlength"), "chopper_minlength"),
        "chopper_quality": _coerce_quality(
            config.get("chopper_quality"), "chopper_quality"),
        "fastp_length_required": _coerce_min_length(
            config.get("chopper_minlength"), "chopper_minlength"),
        "fastp_average_qual": _coerce_quality(
            config.get("chopper_quality"), "chopper_quality"),
        "filtlong_min_length": _coerce_min_length(
            config.get("filtlong_min_length"), "filtlong_min_length"),
        **_max_length_params(config),
        "kraken2_confidence": config.get("kraken2_confidence", 0.0),
        "kraken2_minimum_hit_groups": config.get(
            "kraken2_minimum_hit_groups", 0
        ),

        # Visualization. Krona plots disabled by default - container has
        # permission issues with taxonomy update.
        "enable_krona_plots": config.get("enable_krona_plots", False),

        # nanopore stats for MultiQC disabled - container missing PyYAML.
        "enable_nanopore_stats_mqc": config.get("enable_nanopore_stats_mqc", False),

        # Reporting
        "multiqc_title": analysis_name,
    }


def _resolve_batch_input_mode(config: Dict[str, Any], nanopore_dir: str,
                              sample_handling: str):
    """Decide how batch mode hands its input to nanometanf.

    Returns ``(samplesheet_provided, use_input_dir)``. Scenario E is the
    auto ``--input_dir`` for batch + by_barcode with no samplesheet, scoped
    to by_barcode so single_sample and per_file still generate samplesheets.
    """
    user_input = config.get("input")
    use_input_dir = bool(config.get("use_input_dir_mode", False))
    samplesheet_provided = bool(user_input) and os.path.isfile(user_input)

    if use_input_dir or samplesheet_provided or sample_handling != "by_barcode":
        return samplesheet_provided, use_input_dir

    # A custom-named sample folder (Turex/, Zymo/) is one sample to the
    # form's validator. nanometanf dev (2026-09-03) groups it the same way;
    # an older pipeline recognised only barcodeNN and split such a folder
    # into one sample per file (audit round 5, B4). The generated samplesheet
    # names each folder explicitly, so it is used whenever a folder is not
    # conventionally named, whatever the pipeline version.
    from nanometa_live.core.utils.auto_detect import find_sample_subdirs, is_barcode_named
    custom_dirs = [
        d.name for d in find_sample_subdirs(nanopore_dir)
        if not (is_barcode_named(d.name) or d.name == "unclassified")
    ]
    if custom_dirs:
        logging.info(
            "Batch mode + by_barcode with custom-named sample folders "
            f"({', '.join(sorted(custom_dirs))}): generating a samplesheet "
            "so each folder is one sample."
        )
        return samplesheet_provided, use_input_dir

    logging.info(
        "Batch mode + by_barcode with no samplesheet supplied: "
        "auto-enabling --input_dir so nanometanf INPUT_SCANNER "
        "can discover the barcode layout."
    )
    return samplesheet_provided, True


def _apply_batch_input_params(params: Dict[str, Any], config: Dict[str, Any],
                              main_dir: str, nanopore_dir: str,
                              sample_handling: str, sample_name: str) -> None:
    """Set batch-mode input params on ``params`` in place.

    Four input paths in priority order: a pre-supplied samplesheet
    (config["input"] is an existing file), explicit --input_dir
    (use_input_dir_mode), Scenario E auto --input_dir for batch+by_barcode with
    no samplesheet, else auto-generate a samplesheet from nanopore_dir.
    """
    user_input = config.get("input")
    samplesheet_provided, use_input_dir = _resolve_batch_input_mode(
        config, nanopore_dir, sample_handling)

    if samplesheet_provided:
        params["input"] = str(user_input)
        logging.info(f"Batch mode: using pre-supplied samplesheet at {user_input}")
    elif use_input_dir:
        params["input_dir"] = nanopore_dir
        logging.info(
            f"Batch mode (input_dir): nanometanf INPUT_SCANNER will "
            f"auto-discover layout under {nanopore_dir}"
        )
    else:
        if user_input:
            logging.warning(
                f"config['input']={user_input!r} does not point at an "
                f"existing file; falling back to samplesheet generation"
            )
        # Validate the declared sample_handling matches the directory shape
        # before committing to samplesheet generation.
        validate_sample_handling_layout(sample_handling, nanopore_dir)

        samplesheet_dir = os.path.join(main_dir, "samplesheets")
        os.makedirs(samplesheet_dir, exist_ok=True)
        samplesheet_path = os.path.join(samplesheet_dir, "input_samplesheet.csv")

        # Let ValueError propagate. Silently flipping to realtime mode on
        # samplesheet failure masked configuration mistakes (wrong
        # sample_handling, missing FASTQs, mismatched barcode subdirs).
        # NextflowManager.setup catches this and surfaces it to the GUI.
        generate_samplesheet(
            nanopore_dir,
            samplesheet_path,
            sample_handling=sample_handling,
            sample_name=sample_name,
        )
        params["input"] = samplesheet_path
        logging.info(
            f"Batch mode ({sample_handling}): Generated samplesheet at {samplesheet_path}"
        )


def _apply_realtime_input_params(params: Dict[str, Any], config: Dict[str, Any],
                                 nanopore_dir: str, sample_handling: str,
                                 sample_name: str) -> None:
    """Set realtime-mode input params (watchPath, batching, timeouts) in place."""
    params["realtime_mode"] = True
    params["nanopore_output_dir"] = nanopore_dir
    # nanopore_output_dir alone drives realtime FASTQ monitoring. Do NOT also
    # set input_dir -- the pipeline treats them as mutually exclusive input
    # modes and raises "Multiple input modes detected" if both are non-null.

    if sample_handling == "single_sample":
        params["sample_name"] = sample_name
        logging.info(f"Single-sample mode: Using sample name '{sample_name}'")

    # Default batch_size=1 so existing files process immediately rather than
    # waiting for files to accumulate.
    params["batch_size"] = config.get("batch_size", 1)
    params["min_batch_size"] = config.get("min_batch_size", 1)
    # No batch_interval: nanometanf only logs that legacy value, and with
    # batch_size 1 every file is a batch on arrival (audit round 5, C1).

    # Pre-existing files older than this are skipped at intake (nanometanf
    # max_file_age_minutes, dev 2026-09-03). None = process everything. The
    # former mapping went to max_avg_file_age_minutes, which is only an
    # alert threshold the GUI never displayed, so the field excluded nothing
    # (audit round 5, C2).
    max_file_age = config.get("max_file_age_minutes")
    if max_file_age not in (None, ""):
        params["max_file_age_minutes"] = int(max_file_age)
        logging.info(f"Pre-existing input files older than {max_file_age} min are skipped")

    # Incremental Kraken2 for realtime: each batch classified independently
    # (avoids O(n^2) reprocessing), merged via KRAKEN2_OUTPUT_MERGER, cumulative
    # reports via KRAKEN2_REPORT_GENERATOR.
    params["kraken2_enable_incremental"] = config.get("kraken2_enable_incremental", True)

    # Timeout to prevent indefinite running. An explicit null means "run
    # indefinitely" and must be passed through as JSON null: nanometanf's own
    # default is 60, so OMITTING the key silently reinstates a one-hour
    # cutoff on a run the operator configured to watch forever, and reads
    # arriving after the lull are never screened. nanometanf documents null
    # as indefinite and its realtime monitoring handles it explicitly. When
    # the key is absent entirely, the documented default (60) is written out
    # so the params file and the config agree.
    _apply_realtime_stop_conditions(params, config)

    max_files = config.get("max_files")
    if max_files:
        params["max_files"] = int(max_files)
        logging.info(f"Max files limit set to {max_files}")

    barcode_mode = "with barcode directories" if sample_handling == "by_barcode" else "single sample"
    logging.info(f"Realtime mode ({barcode_mode}): Monitoring {nanopore_dir}")
    if params["kraken2_enable_incremental"]:
        logging.info("Incremental Kraken2 classification enabled for cumulative reporting")


def _apply_realtime_stop_conditions(params: Dict[str, Any], config: Dict[str, Any]) -> None:
    """Set how and when a real-time run stops watching, in place.

    The GUI's auto-stop chip counts the timeout plus the grace period, so
    both must reach the pipeline or the chip and the timer disagree.
    """
    # A hand-edited 0 is read by the GUI countdown as "no timeout" and
    # rejected by nanometanf's schema (minimum 1); send it as the null the
    # GUI already means (audit round 5, C4).
    realtime_timeout = config.get("realtime_timeout_minutes", 60)
    if realtime_timeout is None or int(realtime_timeout) <= 0:
        params["realtime_timeout_minutes"] = None
        logging.info("Realtime timeout disabled: monitoring runs indefinitely")
    else:
        params["realtime_timeout_minutes"] = int(realtime_timeout)
        logging.info(f"Realtime timeout set to {realtime_timeout} minutes")

    # The GUI's auto-stop chip counts timeout plus this grace period, read
    # from the config; the pipeline applied its own default (5) because the
    # value was never sent, so chip and timer disagreed by the difference
    # (audit round 5, C5). nanometanf's schema floors it at 1.
    grace = config.get("realtime_processing_grace_period")
    if grace not in (None, ""):
        try:
            grace_int = int(grace)
        except (TypeError, ValueError):
            grace_int = None
        if grace_int is not None and grace_int >= 1:
            params["realtime_processing_grace_period"] = grace_int
        else:
            logging.warning(
                "realtime_processing_grace_period=%r is not a whole number "
                ">= 1; the pipeline default applies", grace)

    # Assembly is no longer dropped in real time. It used to run on every
    # arriving file and publish each result over the last (round-5 C8, and
    # the assembly audit's A3), so the launch switched it off. The pipeline
    # now accumulates a sample's reads and re-assembles on a cadence, so the
    # operator's switch is honoured; assembly_batch_interval sets the pace.


_launch_warnings: List[str] = []


def add_launch_warning(message: str) -> None:
    """Record a condition the operator must see at Start (see pop_launch_warnings)."""
    if message not in _launch_warnings:
        _launch_warnings.append(message)
        logging.warning(message)


def pop_launch_warnings() -> List[str]:
    """Return and clear the warnings recorded since the last create_nextflow_params."""
    out = list(_launch_warnings)
    _launch_warnings.clear()
    return out


def create_nextflow_params(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create nanometanf parameter dictionary from Nanometa Live configuration.

    Supports two processing modes:
    - 'batch': Process all existing files at once (samplesheet input)
    - 'realtime': Watch directory for new files (watchPath)

    And three sample handling modes:
    - 'single_sample': All files in directory belong to one sample
    - 'per_file': Each file is treated as a separate sample
    - 'by_barcode': Files organized in barcode subdirectories

    Args:
        config: Nanometa Live configuration dictionary

    Returns:
        Dictionary suitable for writing to params.json for nanometanf

    Example:
        >>> config = {
        ...     "nanopore_output_directory": "/data/sequencer",
        ...     "kraken_db": "/data/kraken2_std",
        ...     "main_dir": "/data/results",
        ...     "processing_mode": "batch",
        ...     "sample_handling": "single_sample",
        ...     "sample_name": "my_sample"
        ... }
        >>> params = create_nextflow_params(config)
    """
    _launch_warnings.clear()
    # Extract configuration values with defaults. Normalise paths
    # defensively here as well: most callers go through the
    # ConfigLoader and config_tab save flow which normalise on the way
    # in, but pipeline launches that build a config dict from kwargs
    # (tests, scripts) bypass those gates. Doing it here keeps the
    # launch path symmetric with the readiness check.
    from nanometa_live.core.utils.path_utils import normalise_path
    nanopore_dir = normalise_path(config.get("nanopore_output_directory", ""))
    kraken_db = normalise_path(config.get("kraken_db", ""))
    # IMPORTANT: Use results_output_directory from UI, falling back to main_dir
    main_dir = normalise_path(
        config.get("results_output_directory") or config.get("main_dir", "")
    )

    # Log configuration for debugging
    logging.info(f"Output directory (results_output_directory/main_dir): {main_dir}")

    # Validate critical parameters early
    if not main_dir:
        raise ValueError(
            "No output directory configured. Please set 'Nanometa Live Results Folder (output)' in the UI."
        )

    # In batch mode an operator may bring their own samplesheet
    # (config["input"]) instead of pointing the run at a sequencer
    # output directory. The samplesheet path itself is the input
    # source, so an empty nanopore_output_directory is legitimate.
    # Realtime mode always needs a watch directory, and any batch
    # path that does not resolve to an existing samplesheet still
    # needs nanopore_output_directory to drive samplesheet generation
    # or input_dir auto-discovery.
    samplesheet_input = config.get("input")
    samplesheet_provided = bool(samplesheet_input) and os.path.isfile(
        str(samplesheet_input)
    )
    processing_mode_for_check = config.get("processing_mode", "batch")
    samplesheet_only_mode = (
        processing_mode_for_check == "batch" and samplesheet_provided
    )

    if not nanopore_dir and not samplesheet_only_mode:
        raise ValueError(
            "No input directory configured. Please set 'Nanopore Sequence Data Folder (input)' in the UI."
        )

    analysis_name = config.get("analysis_name", "Nanometa Live Analysis")

    # Get processing mode and sample handling configuration
    processing_mode = config.get("processing_mode", "batch")
    sample_handling = config.get("sample_handling", "by_barcode")
    # Sent as a string whatever the config carried: a YAML `sample_name: 7`
    # loads as an int, and nanometanf's InputDetector takes a String. (A
    # digit-only name is fine on the pipeline side since nanometanf
    # 1.12.0dev typed the parameter string-or-integer; before that nf-schema
    # cast "007" to 7 for its type check and refused it.)
    raw_sample_name = config.get("sample_name", "sample")
    sample_name = "sample" if raw_sample_name is None else str(raw_sample_name)

    logging.info(f"Processing mode: {processing_mode}, Sample handling: {sample_handling}")
    logging.info(f"Input directory: {nanopore_dir}")

    # Get validation species from Watchlist system
    validation_taxids, genome_paths = get_validation_species(config)
    has_species = bool(validation_taxids)

    logging.debug(f"blast_validation={config.get('blast_validation', False)}, has_species={has_species}, taxids={validation_taxids}")

    # Generate pathogen_genomes.json if validation is requested
    # The nanometanf pipeline's VALIDATION workflow requires:
    # 1. run_validation = true
    # 2. pathogen_genomes = path to JSON file with genome info
    # 3. taxids_to_validate = 'auto' or comma-separated list
    pathogen_genomes_path = None
    has_genomes = False
    if config.get("blast_validation", False) and has_species:
        pathogen_genomes_path = _generate_pathogen_genomes_json(config, main_dir)
        # Require the file to actually exist on disk before we promise it to
        # Nextflow. Passing a path that is None or missing makes nanometanf
        # abort at launch with "No such file or directory"; disabling
        # validation instead degrades gracefully (the run still classifies).
        if pathogen_genomes_path and os.path.exists(pathogen_genomes_path):
            has_genomes = True
        else:
            if pathogen_genomes_path:
                logging.error(
                    "pathogen_genomes.json was reported at %s but is not on "
                    "disk; disabling validation for this run.",
                    pathogen_genomes_path,
                )
            pathogen_genomes_path = None

    # blast_validation and run_validation must both be false if we can't actually run validation
    can_run_validation = has_species and has_genomes
    if config.get("blast_validation", False) and not can_run_validation:
        # The switch is on and the run will not validate. The Start toast
        # relays this (NextflowManager.setup collects it); a log line alone
        # left the operator with a switch that showed on while the launch
        # sent blast_validation=false (audit round 5, C16).
        if not has_species:
            add_launch_warning(
                "Confirmation testing is on but no watchlist organism is "
                "enabled, so validation is off for this run.")
        else:
            add_launch_warning(
                "Confirmation testing is on but no reference genome is "
                "available for the watched organisms (genome cache: "
                f"{config.get('genome_cache_dir') or 'default'}), so "
                "validation is off for this run. Download genomes on the "
                "Watchlist tab first.")
    blast_validation_enabled = config.get("blast_validation", False) and can_run_validation
    run_validation_enabled = can_run_validation

    # Targeted assembly reuses the per-organism reads confirmation testing
    # extracts, so without validation there is nothing to assemble for it. The
    # form says so; this is what an operator sees at Start when the two
    # settings disagree (assembly audit Stage 2).
    if (config.get("enable_assembly", False)
            and str(config.get("assembly_scope", "metagenome")) in ("targeted", "both")
            and not can_run_validation):
        scope = str(config.get("assembly_scope"))
        add_launch_warning(
            "Targeted assembly needs confirmation testing to select the "
            "organism's reads, and it is not running, so "
            + ("no assembly will be produced."
               if scope == "targeted"
               else "only the whole-sample assembly will run."))
    if config.get("enable_assembly", False) and config.get("assembly_allow_low_depth"):
        add_launch_warning(
            "Low-depth assembly is allowed: contigs may be fragments rather "
            "than genomes, and every result is labelled as such.")

    if config.get("blast_validation", False) and not can_run_validation:
        if not has_species:
            logging.warning(
                "blast_validation is enabled but no watchlist species configured. "
                "Disabling validation (requires species to validate against). "
                "Enable pathogens in the Watchlist & Preparation tab to use validation."
            )
        elif not has_genomes:
            logging.warning(
                "blast_validation is enabled but no pathogen genomes downloaded. "
                "Disabling validation (requires reference genomes). "
                "Download pathogen genomes in the Watchlist & Preparation tab first."
            )

    kraken2_memory_mapping = _resolve_kraken2_memory_mapping(config)

    params = _build_base_params(
        config, main_dir, kraken_db, analysis_name,
        run_validation_enabled, blast_validation_enabled, kraken2_memory_mapping,
    )

    # Size the Kraken2 memory request from the measured database rather
    # than nanometanf's MiniKraken-sized default; omitted when the DB is
    # not measurable. See _resolve_kraken2_memory_gb.
    kraken2_memory_gb = _resolve_kraken2_memory_gb(config)
    if kraken2_memory_gb is not None:
        params["kraken2_memory_gb"] = kraken2_memory_gb

    # Per-task memory reservation under memory mapping, sized from the same
    # measured database. See _resolve_kraken2_task_memory_gb.
    task_memory_gb = _resolve_kraken2_task_memory_gb(config)
    if task_memory_gb is not None:
        params["kraken2_task_memory_gb"] = task_memory_gb

    # The host's CPU and memory ceilings (shared with the on-demand launch).
    params.update(resource_ceiling_params(config))

    # Add validation species if configured (from Watchlist or legacy config)
    if has_species and validation_taxids:
        # Convert to comma-separated string for taxids_to_validate (schema type: string)
        if isinstance(validation_taxids, list):
            taxids_str = ",".join(str(t) for t in validation_taxids)
        else:
            taxids_str = str(validation_taxids)

        # priority_samples is deliberately NOT sent. nanometanf matches it
        # against sample ids (a FASTQ stem contains() or matches() the
        # pattern); the watchlist taxids that used to travel there never
        # matched a sample and each was evaluated as a regex (audit round
        # 5, B2 and C6). The GUI has no priority-sample control.
        params["taxids_to_validate"] = taxids_str  # For VALIDATION subworkflow (string)
        logging.info(f"Configured {len(validation_taxids)} species for validation")

        # Add pathogen_genomes JSON path if available
        if pathogen_genomes_path:
            params["pathogen_genomes"] = str(pathogen_genomes_path)
            logging.info(f"Pathogen genomes JSON: {pathogen_genomes_path}")
            # Companion authoritative taxid->name map (written alongside it), so
            # the aggregator names results deterministically regardless of report
            # timing. Only promise it to Nextflow if it actually exists on disk.
            names_path = os.path.join(
                os.path.dirname(str(pathogen_genomes_path)),
                "validation_taxon_names.json",
            )
            if os.path.exists(names_path):
                params["validation_taxon_names"] = names_path
        elif genome_paths:
            logging.info(f"Found {len(genome_paths)} downloaded genomes for validation")

    # Set input parameters based on processing mode and sample handling.
    # Batch mode offers four input paths, checked in priority order:
    #   1. config["input"] is an existing file -> pass through verbatim
    #      (supports the "bring your own samplesheet" workflow).
    #   2. config["use_input_dir_mode"] is true -> emit --input_dir for the
    #      nanometanf INPUT_SCANNER subworkflow (explicit opt-in).
    #   3. Scenario E: batch + by_barcode with no pre-built samplesheet
    #      auto-enables --input_dir so the INPUT_SCANNER can discover the
    #      barcode* subdirectory layout itself. This removes a silent GUI
    #      regression where the missing flag caused the run to fall back
    #      to realtime mode without any user-visible warning.
    #   4. Otherwise -> auto-generate a samplesheet from nanopore_dir.
    if processing_mode == "batch":
        _apply_batch_input_params(
            params, config, main_dir, nanopore_dir, sample_handling, sample_name
        )
    else:
        _apply_realtime_input_params(
            params, config, nanopore_dir, sample_handling, sample_name
        )

    # Chunked batch mode: the first chunk of every sample is classified before
    # the second of any, so every barcode has a preliminary report after one
    # round. It runs on the incremental path, so that switch is forced on with
    # it. Real-time mode chunks per file already and ignores the parameter.
    if processing_mode != "realtime":
        chunking = bool(config.get("batch_chunking", True))
        params["batch_chunking"] = chunking
        params["batch_first_chunk_files"] = max(1, int(config.get("batch_first_chunk_files") or 1))
        params["batch_chunk_growth"] = max(1.0, float(config.get("batch_chunk_growth") or 2.0))
        if chunking:
            params["kraken2_enable_incremental"] = True

    # Add email if provided
    if "email" in config and config["email"]:
        params["email"] = config["email"]

    # Dual-input guard. nanometanf rejects a run that specifies more than
    # one input source because INPUT_SCANNER would not know which mode to
    # use. _validate_single_input_source raises a precise Python message
    # before Nextflow starts, instead of the opaque "Multiple input modes
    # detected" error.
    _validate_single_input_source(params)

    return params


def create_nextflow_config(config: Dict[str, Any]) -> str:
    """
    Create custom nextflow.config content for resource limits and profile.

    Notes on 2026-04-21 audit cleanup:
    - The legacy ``params { max_cpus / max_memory / max_time }`` block has
      been removed; those keys are not part of nanometanf's schema and
      Nextflow emitted invalid-param warnings each run.
    - The FASTP ``withName`` block is only emitted when ``qc_tool == "fastp"``
      so the default (chopper) pipeline does not carry dead config.
    - Braces are emitted literally (no Python f-string double-brace artefacts).

    Args:
        config: Nanometa Live configuration dictionary

    Returns:
        String content suitable for writing to a Nextflow ``-c`` config file.
    """
    qc_tool = str(config.get("qc_tool", "chopper")).lower()

    # Default to ``conda`` to match the project convention documented in
    # CLAUDE.md ("Nanometa pipeline_profile is conda, never docker").
    # The legacy "docker" default was a remnant of the original nf-core
    # template and contradicted every actual deployment.
    profile = config.get("pipeline_profile", "conda")
    # Only the first component decides the engine ("conda,server" is a
    # supported comma-form; the extra components are plain Nextflow
    # profiles). Without the split a comma value fell into the docker
    # else-branch and enabled a runtime the operator never chose.
    profile = str(profile).split(",", 1)[0].strip()

    # Profile-specific container runtime settings. Using explicit string
    # concatenation (rather than nested f-strings with doubled braces) to avoid
    # the Groovy interpolation artefact called out in the audit.
    if profile in ("singularity", "apptainer"):
        profile_block = (
            "// Singularity configuration\n"
            "singularity {\n"
            "    enabled = true\n"
            "    autoMounts = true\n"
            "}\n\n"
            "// Docker configuration\n"
            "docker {\n"
            "    enabled = false\n"
            "}\n"
        )
    elif profile == "conda":
        profile_block = (
            "// Conda profile selected - no container runtime configured\n"
            "docker {\n"
            "    enabled = false\n"
            "}\n\n"
            "singularity {\n"
            "    enabled = false\n"
            "}\n"
        )
    else:
        profile_block = (
            "// Docker configuration\n"
            "docker {\n"
            "    enabled = true\n"
            "    runOptions = '-u $(id -u):$(id -g)'\n"
            "}\n\n"
            "// Singularity configuration\n"
            "singularity {\n"
            "    enabled = false\n"
            "}\n"
        )

    # Deliberately NO withName block for KRAKEN2_KRAKEN2. This file is
    # passed via ``-c``, which outranks every nanometanf config layer, so a
    # block here silently flattens the pipeline's own sizing
    # (cpus = max(4, max_cpus/max_classification_forks), memory from
    # --kraken2_memory_gb, resourceLimits ceiling). The removed pin
    # (cpus = 1 from the retired kraken_cores default, memory = 8.GB) made
    # every GUI-launched classification single-threaded (2026-08-18 audit).
    # No per-process CPU pins for validation either: the former
    # BLAST_BLASTN / EXTRACT_VALIDATION_SEQS blocks named processes that do
    # not exist in nanometanf (BLASTN_VALIDATION, EXTRACT_READS_BY_TAXID),
    # so they did nothing, and a real pin would repeat the KRAKEN2 mistake.
    # CPU sizing travels as --max_cpus (audit round 5, A9b).
    withname_blocks = [
        "    // NanoPlot QC\n"
        "    withName: 'NANOPLOT' {\n"
        "        cpus = 2\n"
        "        memory = '4.GB'\n"
        "    }\n",
    ]
    if qc_tool == "fastp":
        withname_blocks.insert(
            1,
            "    // FASTP quality filtering\n"
            "    withName: 'FASTP' {\n"
            "        cpus = 2\n"
            "        memory = '4.GB'\n"
            "    }\n",
        )
    process_block = "process {\n" + "\n".join(withname_blocks) + "}\n"

    config_content = (
        "// Custom Nextflow configuration for Nanometa Live\n"
        "// Auto-generated from Nanometa Live configuration\n"
        "\n"
        "// Allow overwriting report files from previous runs\n"
        "report {\n"
        "    overwrite = true\n"
        "}\n"
        "\n"
        "timeline {\n"
        "    overwrite = true\n"
        "}\n"
        "\n"
        "trace {\n"
        "    overwrite = true\n"
        "}\n"
        "\n"
        + process_block
        + "\n"
        + profile_block
    )

    return config_content


def validate_nanometanf_params(params: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Validate that all required nanometanf parameters are present and valid.

    Supports three input modes:
    - samplesheet: requires input
    - scan: requires input_dir
    - realtime: requires nanopore_output_dir

    Args:
        params: Dictionary of nanometanf parameters

    Returns:
        Tuple of (success: bool, message: str)

    Example:
        >>> params = {
        ...     "input_dir": "/data/seq",
        ...     "kraken2_db": "/data/kraken",
        ...     "outdir": "/data/results"
        ... }
        >>> valid, msg = validate_nanometanf_params(params)
        >>> # Returns True if paths exist
    """
    import re

    # Always required parameters
    always_required = ["kraken2_db", "outdir"]

    for param in always_required:
        if param not in params:
            return False, f"Missing required parameter: {param}"
        if not params[param]:
            return False, f"Required parameter is empty: {param}"

    # Determine which input mode is being used
    has_samplesheet_input = "input" in params and params["input"]
    has_input_dir = "input_dir" in params and params["input_dir"]
    has_realtime_input = "nanopore_output_dir" in params and params["nanopore_output_dir"]

    # Validate at least one input mode is specified
    if not (has_samplesheet_input or has_input_dir or has_realtime_input):
        return (
            False,
            "Missing input. Must specify one of: "
            "input (samplesheet), input_dir, or nanopore_output_dir"
        )

    # Validate Kraken2 database. Delegates to the canonical check in
    # core.utils.kraken_utils so the launch-time gate uses the same
    # required-files list as the readiness panel and Configuration tab
    # validation -- if those three diverge, an operator can pass one
    # check and fail another with the same path.
    from nanometa_live.core.utils.kraken_utils import check_kraken_db
    kraken_db = params["kraken2_db"]
    if not os.path.isdir(kraken_db):
        return False, f"Kraken2 database directory not found: {kraken_db}"
    valid, missing_files = check_kraken_db(kraken_db)
    if not valid:
        return (
            False,
            f"Kraken2 database missing required files: {', '.join(missing_files)}"
        )

    # Validate input based on mode
    if has_samplesheet_input:
        samplesheet_path = params["input"]
        if not os.path.isfile(samplesheet_path):
            return False, f"Samplesheet not found: {samplesheet_path}"
        # Verify samplesheet has content
        with open(samplesheet_path, 'r') as f:
            lines = f.readlines()
            if len(lines) < 2:
                return False, f"Samplesheet is empty or has no samples: {samplesheet_path}"
        logging.info(f"Samplesheet mode: Using {samplesheet_path} with {len(lines) - 1} samples")

    elif has_input_dir:
        input_dir = params["input_dir"]
        if not os.path.isdir(input_dir):
            return False, f"input_dir not found: {input_dir}"
        logging.info(f"input_dir mode: nanometanf INPUT_SCANNER will discover layout under {input_dir}")

    elif has_realtime_input:
        input_dir = params["nanopore_output_dir"]
        if not os.path.isdir(input_dir):
            logging.warning(f"Input directory does not exist yet: {input_dir}")
            logging.warning("Pipeline will wait for directory to appear...")
        logging.info(f"Realtime mode: Monitoring {input_dir} for new files")

    # Validate output directory can be created
    outdir = params["outdir"]
    outdir_parent = os.path.dirname(outdir)

    if outdir_parent and not os.path.isdir(outdir_parent):
        return (
            False,
            f"Output directory parent does not exist: {outdir_parent}"
        )


    return True, "Validation successful"


