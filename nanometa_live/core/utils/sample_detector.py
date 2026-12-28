"""
Sample detection utilities for Nanometa Live v2.0.

This module provides functions to automatically detect available samples
from nanometanf output files, supporting both barcoded and non-barcoded runs.

Includes mtime-based caching for get_available_samples() to reduce filesystem
overhead from repeated glob scans on each polling interval.
"""

import os
import glob
import logging
import threading
from typing import List, Dict, Optional, Set, Tuple

from nanometa_live.core.utils.canonical_loaders import load_manifest
from nanometa_live.core.utils.racy_stamps import read_started_ns, stored_too_close


def set_cache_capacity(n_samples: int) -> None:
    """Deferred import: loader_utils imports this module at module level,
    so the reverse import must happen at call time."""
    from nanometa_live.core.utils import loader_utils
    loader_utils.set_cache_capacity(n_samples)

# Module-level cache for sample detection.
# Stores (dir_mtimes_fingerprint, cached_sample_list, read start in ns)
# keyed by main_dir. An entry whose read started within the racy window of a
# folder's mtime is read again on the next lookup (``racy_stamps``).
_sample_cache_lock = threading.Lock()
_sample_cache: Dict[str, Tuple[Tuple[Tuple[str, Optional[int]], ...], List[str], int]] = {}
# get_sample_file_mapping's mtime cache, same key discipline as above.
_file_mapping_cache: Dict[str, Tuple[Tuple[Tuple[str, Optional[int]], ...], Dict, int]] = {}

# Output subdirectories whose mtime we monitor for cache invalidation.
#
# "canonical" is watched because the cached result may have come from
# canonical/_manifest.json rather than from a directory scan; without it, a
# manifest rewritten while the output directories are quiet would not
# invalidate the cache.
_WATCHED_SUBDIRS = (
    "kraken2", "fastp", "seqkit", "nanoplot", "validation", "canonical",
)

# Per-sample folders nanometanf publishes under kraken2/<sample>/ in the
# incremental layout, in order of first appearance on a live run.
_NESTED_SAMPLE_SUBDIRS = ("reports", "batch_reports", "batches", "stats")


def get_failed_samples(main_dir: str) -> set:
    """Samples the pipeline recorded as attempted but producing no output.

    nanometanf writes ``failed_samples`` into canonical/_manifest.json: the
    samples it ran that emitted no QC output, usually a tool failure absorbed
    by conf/error_isolation.config. This is the authoritative record, as
    against the GUI's own inference from files on disk.

    ``null`` in the manifest means the pipeline could not determine the
    answer, which is NOT "nothing failed" -- so it yields an empty set and
    the caller marks nothing on that basis, rather than claiming a clean run.
    An empty list is a determined "none failed" and yields the same empty
    set; the two agree on what the caller should do, and only differ in what
    they justify claiming, which is not this function's decision to make.
    """
    try:
        manifest = load_manifest(main_dir)
    except (OSError, ValueError):
        return set()
    if not isinstance(manifest, dict):
        return set()
    failed = manifest.get("failed_samples")
    if not isinstance(failed, list):
        return set()
    return {str(s) for s in failed if s}


def _samples_from_manifest(main_dir: str) -> Optional[List[str]]:
    """Sample list from the canonical manifest, or None when unusable.

    Returns None both when no manifest exists and when it lists no samples,
    so the caller falls through to the directory scan in either case.
    """
    manifest = load_manifest(main_dir)
    if manifest is None:
        return None
    manifest_samples = manifest.get("samples", [])
    if not manifest_samples:
        return None
    logging.debug(
        "Using manifest-based sample detection: %d samples",
        len(manifest_samples),
    )
    return ["All Samples"] + sorted(manifest_samples)


def _get_dir_mtimes(main_dir: str) -> Tuple[Tuple[str, Optional[int]], ...]:
    """Return a hashable fingerprint of top-level output directory mtimes
    (``st_mtime_ns``; None for a folder that does not exist)."""
    mtimes: List[Tuple[str, Optional[int]]] = []
    for subdir in _WATCHED_SUBDIRS:
        path = os.path.join(main_dir, subdir)
        try:
            mtimes.append((subdir, os.stat(path).st_mtime_ns))
        except OSError:
            mtimes.append((subdir, None))
    return tuple(mtimes)


def _trusted(cached, current_mtimes) -> bool:
    """A cached entry answers when its folder stamps are unchanged and were
    not written within the racy window of its read (``racy_stamps``)."""
    if cached is None or cached[0] != current_mtimes:
        return False
    return not stored_too_close((m for _d, m in current_mtimes), cached[2])


def invalidate_sample_cache():
    """Clear the sample-detection and file-mapping caches (e.g. after data changes).

    Both are keyed on the same directory mtimes and both are run-scoped;
    ``_file_mapping_cache`` was listed as cleared here by the cache inventory
    but cleared by nothing, so a new run into the same outdir could be
    answered with the previous run's file mapping (audit 2026-11-06, 37).
    """
    with _sample_cache_lock:
        _sample_cache.clear()
        _file_mapping_cache.clear()


def resolve_analysis_directory(main_dir: str) -> str:
    """
    Resolve the actual analysis directory from a base directory.

    If main_dir contains analysis output directly (e.g., kraken2/ folder),
    return it as-is. If main_dir is a base directory containing analysis
    subdirectories (e.g., analysis_20251210_164228/), return the most recent one.

    Args:
        main_dir: Path to main directory (may be base or analysis directory)

    Returns:
        Path to directory containing actual analysis output
    """
    if not main_dir or not os.path.exists(main_dir):
        return main_dir

    # Check if this directory already has analysis output
    kraken_dir = os.path.join(main_dir, "kraken2")
    if os.path.exists(kraken_dir):
        return main_dir

    # Check for analysis subdirectories (named analysis_YYYYMMDD_HHMMSS)
    analysis_pattern = os.path.join(main_dir, "analysis_*")
    analysis_dirs = glob.glob(analysis_pattern)

    if not analysis_dirs:
        return main_dir

    # Sort by modification time to get the most recent; between folders of
    # equal mtime the later name wins (the names carry the start time).
    # Without the name the tie was decided by the filesystem's listing
    # order, which differs between APFS and Linux.
    analysis_dirs_sorted = sorted(
        analysis_dirs,
        key=lambda x: (os.path.getmtime(x), os.path.basename(x)),
        reverse=True
    )

    # Check if the most recent has actual output with report files
    for analysis_dir in analysis_dirs_sorted:
        if os.path.isdir(analysis_dir):
            kraken_check = os.path.join(analysis_dir, "kraken2")
            if os.path.exists(kraken_check):
                # Verify there are actual report files, not just an empty directory
                report_patterns = [
                    os.path.join(kraken_check, "*.kraken2.report.txt"),
                ]
                has_reports = any(
                    glob.glob(pattern) for pattern in report_patterns
                )
                if has_reports:
                    logging.info(f"Resolved analysis directory: {analysis_dir}")
                    return analysis_dir
                else:
                    logging.debug(f"Skipping {analysis_dir} - kraken2 dir exists but no report files")

    # Return most recent even if no kraken2 output yet
    if analysis_dirs_sorted:
        most_recent = analysis_dirs_sorted[0]
        if os.path.isdir(most_recent):
            logging.info(f"Using most recent analysis directory: {most_recent}")
            return most_recent

    return main_dir


def extract_sample_name(filename: str) -> str:
    """
    Extract sample name from nanometanf output filename.

    Strips file extensions and batch suffixes to group multiple batches
    of the same sample together for visualization.

    Args:
        filename: Name of the file (e.g., "barcode01_batch0.kraken2.report.txt")

    Returns:
        Sample name without extensions and batch suffix (e.g., "barcode01")

    Examples:
        >>> extract_sample_name("barcode01.kraken2.report.txt")
        'barcode01'
        >>> extract_sample_name("barcode01_batch0.kraken2.report.txt")
        'barcode01'
        >>> extract_sample_name("sample_A.fastp.json")
        'sample_A'
        >>> extract_sample_name("unclassified_batch2.kraken2.txt")
        'unclassified'
    """
    import re

    # Get basename without directory
    base = os.path.basename(filename)

    # Remove common nanometanf file extensions
    # Order matters - longer extensions must come first
    extensions_to_remove = [
        '.cumulative.kraken2.report.txt',  # Incremental mode cumulative reports (must be first)
        '.kraken2.report.txt',  # nanometanf v1.2+
        '.kraken2.txt',
        '.fastp.json',
        '.txt',
        '.json'
    ]

    for ext in extensions_to_remove:
        if base.endswith(ext):
            base = base[:-len(ext)]
            break

    # Strip batch suffix (e.g., _batch0, _batch1, _batch2, etc.)
    # This groups multiple batches of the same sample together
    base = re.sub(r'[._]batch_?\d+$', '', base)

    return base


def detect_samples_from_kraken(kraken_dir: str) -> Set[str]:
    """
    Detect available samples from Kraken2 output directory.

    Supports both flat (v1.2+) and nested per-sample subdirectory (v1.5)
    output structures:
    - Flat: ``kraken2/{sample_id}.cumulative.kraken2.report.txt``
    - Nested: ``kraken2/{sample_id}/batch_reports/{sample_id}_batch0.kraken2.report.txt``

    Args:
        kraken_dir: Path to kraken2 output directory

    Returns:
        Set of sample names found
    """
    samples = set()

    if not os.path.exists(kraken_dir):
        logging.debug(f"Kraken2 directory not found: {kraken_dir}")
        return samples

    # Find Kraken2 report files at the TOP level only.
    # Files inside per-sample subdirectories (v1.5 nested structure) are
    # handled separately below -- we use the directory name as the sample,
    # not the batch filename (which would produce spurious "batch_0" etc.).
    kreport_patterns = [
        os.path.join(kraken_dir, "*.cumulative.kraken2.report.txt"),  # Incremental mode cumulative
        os.path.join(kraken_dir, "*.kraken2.report.txt"),  # nanometanf v1.2+
    ]
    kreport_files = []
    for pattern in kreport_patterns:
        kreport_files.extend(glob.glob(pattern))

    for file_path in kreport_files:
        sample_name = extract_sample_name(file_path)
        samples.add(sample_name)
        logging.debug(f"Detected sample from Kraken2: {sample_name}")

    # v1.5 nested structure: detect sample subdirectories that contain any
    # of nanometanf's per-sample folders, in case no top-level cumulative
    # report has been written yet (early in a run). ``reports/`` is the
    # FIRST to appear -- KRAKEN2_INCREMENTAL_CLASSIFIER publishes its
    # per-batch report there before KRAKEN2_OUTPUT_MERGER creates
    # batch_reports/ and stats/. Recognising only the later folders left the
    # sample list empty while the aggregate already carried the sample's
    # reads, and because get_available_samples caches on the TOP-LEVEL
    # directory mtimes, a folder appearing inside an existing sample dir
    # never refreshed that empty list (round-4 replay, R1 22:53:15-22:53:55).
    try:
        kraken_entries = os.listdir(kraken_dir)
    except OSError:
        logging.debug("Cannot list kraken2 directory (may have been removed): %s", kraken_dir)
        return samples
    for item in kraken_entries:
        item_path = os.path.join(kraken_dir, item)
        if not os.path.isdir(item_path):
            continue
        has_batch_subdir = any(
            os.path.isdir(os.path.join(item_path, sub))
            for sub in _NESTED_SAMPLE_SUBDIRS
        )
        if has_batch_subdir and item not in samples:
            samples.add(item)
            logging.debug(f"Detected sample from Kraken2 v1.5 subdirectory: {item}")

    return samples


def detect_samples_from_fastp(fastp_dir: str) -> Set[str]:
    """
    Detect available samples from FASTP output directory.

    Args:
        fastp_dir: Path to fastp output directory

    Returns:
        Set of sample names found
    """
    samples = set()

    if not os.path.exists(fastp_dir):
        logging.debug(f"FASTP directory not found: {fastp_dir}")
        return samples

    # Find all fastp JSON files
    fastp_files = glob.glob(os.path.join(fastp_dir, "*.fastp.json"))

    for file_path in fastp_files:
        sample_name = extract_sample_name(file_path)
        samples.add(sample_name)
        logging.debug(f"Detected sample from FASTP: {sample_name}")

    return samples


def detect_samples_from_blast(blast_dir: str) -> Set[str]:
    """
    Detect available samples from BLAST output directory.

    Args:
        blast_dir: Path to blast output directory

    Returns:
        Set of sample names found
    """
    samples = set()

    if not os.path.exists(blast_dir):
        logging.debug(f"BLAST directory not found: {blast_dir}")
        return samples

    # nanometanf publishes sample_taxid<tid>.blast.tsv; the bare .txt form is
    # the legacy layout. The old *.txt-only glob never matched a current
    # pipeline file, so a sample whose only output so far was validation data
    # went undetected.
    blast_files = glob.glob(os.path.join(blast_dir, "*.blast.tsv"))
    blast_files.extend(glob.glob(os.path.join(blast_dir, "*.txt")))

    for file_path in blast_files:
        filename = os.path.basename(file_path)
        base = filename.replace('.blast.tsv', '').replace('.txt', '')

        # If format is sample_taxid, extract just sample part
        if '_' in base:
            sample_name = base.rsplit('_', 1)[0]
        else:
            sample_name = base

        samples.add(sample_name)
        logging.debug(f"Detected sample from BLAST: {sample_name}")

    return samples


def detect_samples_from_seqkit(seqkit_dir: str) -> Set[str]:
    """
    Detect available samples from seqkit output directory.

    Used when QC tool is chopper (nanometanf default).

    Args:
        seqkit_dir: Path to seqkit output directory

    Returns:
        Set of sample names found
    """
    samples = set()

    if not os.path.exists(seqkit_dir):
        logging.debug(f"Seqkit directory not found: {seqkit_dir}")
        return samples

    # Find all seqkit TSV files
    tsv_files = glob.glob(os.path.join(seqkit_dir, "*.tsv"))

    for file_path in tsv_files:
        filename = os.path.basename(file_path)
        # Remove .tsv extension
        sample_name = filename.replace('.tsv', '')
        # Strip any batch suffixes
        import re
        sample_name = re.sub(r'_batch\d+$', '', sample_name)
        samples.add(sample_name)
        logging.debug(f"Detected sample from seqkit: {sample_name}")

    # Realtime incremental layout: seqkit/<sample>/batch_stats/*.tsv is
    # written before the flat <sample>.tsv exists, so early in a realtime
    # run it is the only seqkit evidence of the sample.
    for stats_file in glob.glob(
            os.path.join(seqkit_dir, "*", "batch_stats", "*.tsv")):
        sample_name = os.path.basename(
            os.path.dirname(os.path.dirname(stats_file)))
        samples.add(sample_name)

    return samples


def detect_samples_from_nanoplot(nanoplot_dir: str) -> Set[str]:
    """
    Detect available samples from NanoPlot output directory.

    NanoPlot typically organizes output in sample subdirectories.

    Args:
        nanoplot_dir: Path to nanoplot output directory

    Returns:
        Set of sample names found
    """
    samples = set()

    if not os.path.exists(nanoplot_dir):
        logging.debug(f"NanoPlot directory not found: {nanoplot_dir}")
        return samples

    # NanoPlot usually creates subdirectories per sample
    try:
        nanoplot_entries = os.listdir(nanoplot_dir)
    except OSError:
        logging.debug("Cannot list NanoPlot directory (may have been removed): %s", nanoplot_dir)
        return samples
    for item in nanoplot_entries:
        item_path = os.path.join(nanoplot_dir, item)
        if os.path.isdir(item_path):
            # Check if it contains NanoStats.txt
            nanostats_path = os.path.join(item_path, "NanoStats.txt")
            if os.path.exists(nanostats_path):
                samples.add(item)
                logging.debug(f"Detected sample from NanoPlot: {item}")

    return samples


def get_available_samples(main_dir: str) -> List[str]:
    """
    Get unified list of available samples from nanometanf output.

    Scans multiple output directories (kraken2, fastp, blast) and returns
    a sorted list of all detected samples, with "All Samples" as the first option.

    Args:
        main_dir: Main nanometanf output directory

    Returns:
        Sorted list of sample names, starting with "All Samples"

    Example:
        >>> samples = get_available_samples("/path/to/results")
        >>> print(samples)
        ['All Samples', 'barcode01', 'barcode02', 'unclassified']
    """
    # Auto-resolve to analysis directory if needed
    main_dir = resolve_analysis_directory(main_dir)

    # Mtime-based cache: check whether any watched output directory has
    # changed since the last scan.  This reduces ~384 globs to ~5
    # os.stat() calls on cache hits.
    #
    # The cache is consulted before the canonical manifest on purpose. The
    # manifest check re-reads and re-parses _manifest.json on every call, so
    # placing it first meant a run that has a manifest never reached the
    # cache and paid a json.load per call -- and get_available_samples is
    # called several times per poll.
    started = read_started_ns()
    current_mtimes = _get_dir_mtimes(main_dir)
    with _sample_cache_lock:
        cached = _sample_cache.get(main_dir)
        if _trusted(cached, current_mtimes):
            stored_result = cached[1]
            logging.debug("Sample detection cache hit for %s", main_dir)
            set_cache_capacity(len(stored_result))
            return stored_result

    # The manifest is UNIONED with disk discovery, never a replacement. It is
    # written once, at session end, so on a Continue into a populated outdir
    # it describes the previous run: a barcode whose output first appears in
    # the continued run was invisible to the selector for the whole run
    # (round-4 audit, H7, observed live). The manifest still contributes the
    # samples it names (marked, never hidden, when their files are gone) and
    # ``failed_samples`` through get_failed_samples.
    manifest_result = _samples_from_manifest(main_dir)
    discovered = _detect_all_samples(main_dir)
    if manifest_result is not None:
        discovered.update(s for s in manifest_result if s != "All Samples")

    # Always add "All Samples" as the first option
    result = ["All Samples"] + sorted(discovered)

    # Store in mtime cache
    with _sample_cache_lock:
        _sample_cache[main_dir] = (current_mtimes, result, started)

    # Size the loader caches for this sample population; a fixed cap
    # thrashed above ~33 samples (round-2 audit, 2026-08-22).
    set_cache_capacity(len(result))

    return result


def _detect_all_samples(main_dir: str) -> Set[str]:
    """Union of sample names across every output family."""
    all_samples: Set[str] = set()
    all_samples.update(
        detect_samples_from_kraken(os.path.join(main_dir, "kraken2")))
    all_samples.update(
        detect_samples_from_fastp(os.path.join(main_dir, "fastp")))
    # seqkit is used with the chopper QC tool
    all_samples.update(
        detect_samples_from_seqkit(os.path.join(main_dir, "seqkit")))
    all_samples.update(
        detect_samples_from_nanoplot(os.path.join(main_dir, "nanoplot")))
    # BLAST: nanometanf v1.1+ publishes to validation/blast/
    blast_dir = os.path.join(main_dir, "validation", "blast")
    if not os.path.exists(blast_dir):
        blast_dir = os.path.join(main_dir, "blast")
    all_samples.update(detect_samples_from_blast(blast_dir))
    return all_samples


def _sample_output_files(main_dir: str, sample: str) -> Dict[str, List[str]]:
    """Per-family output files for one sample (kraken2/fastp/blast)."""
    sample_files: Dict[str, List[str]] = {}

    kraken_dir = os.path.join(main_dir, "kraken2")
    kraken_files: List[str] = []
    # Match nanometanf report naming: standard, batch-suffixed, and the
    # realtime cumulative report -- which is written FIRST in realtime mode
    # and may be the only top-level report a sample has early in a run.
    # Without it the selector's "produced no output files" marker fired on
    # samples whose cumulative data was rendering at that moment.
    # The nested incremental layout counts too: between a sample's first
    # per-batch report and its first cumulative flush only
    # kraken2/<sample>/batch_reports/ exists, and the flat-only globs marked
    # a classifying barcode as having produced nothing (round-4 audit, H17).
    for pattern in (
        os.path.join(kraken_dir, f"{sample}.kraken2.report.txt"),
        os.path.join(kraken_dir, f"{sample}.cumulative.kraken2.report.txt"),
        os.path.join(kraken_dir, f"{sample}_*.kraken2.report.txt"),
        os.path.join(kraken_dir, sample, "batch_reports", "*.kraken2.report.txt"),
    ):
        kraken_files.extend(glob.glob(pattern))
    if kraken_files:
        sample_files['kraken2'] = sorted(kraken_files)

    # seqkit QC (mutually exclusive with fastp): flat per-sample TSV plus
    # the realtime incremental batch stats.
    seqkit_dir = os.path.join(main_dir, "seqkit")
    seqkit_files: List[str] = []
    for pattern in (
        os.path.join(seqkit_dir, f"{sample}.tsv"),
        os.path.join(seqkit_dir, sample, "batch_stats", "*.tsv"),
    ):
        seqkit_files.extend(glob.glob(pattern))
    if seqkit_files:
        sample_files['seqkit'] = sorted(seqkit_files)

    fastp_dir = os.path.join(main_dir, "fastp")
    fastp_files: List[str] = []
    for pattern in (
        os.path.join(fastp_dir, f"{sample}.fastp.json"),
        os.path.join(fastp_dir, f"{sample}_*.fastp.json"),
    ):
        fastp_files.extend(glob.glob(pattern))
    if fastp_files:
        sample_files['fastp'] = sorted(fastp_files)

    # BLAST files (nanometanf v1.1+ publishes to validation/blast/)
    blast_dir = os.path.join(main_dir, "validation", "blast")
    if not os.path.exists(blast_dir):
        blast_dir = os.path.join(main_dir, "blast")
    blast_files = glob.glob(os.path.join(blast_dir, f"{sample}_*.blast.tsv"))
    blast_files.extend(glob.glob(os.path.join(blast_dir, f"{sample}_*.txt")))
    if blast_files:
        sample_files['blast'] = sorted(blast_files)

    return sample_files


def get_sample_file_mapping(main_dir: str) -> Dict[str, Dict[str, List[str]]]:
    """
    Create a mapping of samples to their output file paths.

    Finds all batch files for each sample and returns them as lists,
    allowing data loaders to combine multiple batches.

    Args:
        main_dir: Main nanometanf output directory

    Returns:
        Dictionary mapping sample names to lists of file paths:
        {
            'barcode01': {
                'kraken2': ['/path/kraken2/barcode01_batch0.kraken2.report.txt',
                           '/path/kraken2/barcode01_batch1.kraken2.report.txt'],
                'fastp': ['/path/fastp/barcode01_batch0.fastp.json',
                         '/path/fastp/barcode01_batch1.fastp.json'],
                'blast': ['/path/blast/barcode01_*.blast.tsv']
            },
            ...
        }
    """
    # Mtime cache, same idiom as get_available_samples above: the function
    # runs 6 globs per sample per call, and the sample callbacks invoke it
    # every tick (round-2 audit, 2026-08-22).
    started = read_started_ns()
    current_mtimes = _get_dir_mtimes(main_dir)
    with _sample_cache_lock:
        cached = _file_mapping_cache.get(main_dir)
        if _trusted(cached, current_mtimes):
            return cached[1]

    mapping = {}

    # Skip "All Samples" virtual sample
    for sample in get_available_samples(main_dir):
        if sample == "All Samples":
            continue
        sample_files = _sample_output_files(main_dir, sample)
        if sample_files:
            mapping[sample] = sample_files

    with _sample_cache_lock:
        _file_mapping_cache[main_dir] = (current_mtimes, mapping, started)

    return mapping


def is_barcoded_run(main_dir: str) -> bool:
    """
    Determine if the run is barcoded based on sample names.

    A run is considered barcoded if any sample name starts with "barcode".

    Args:
        main_dir: Main nanometanf output directory

    Returns:
        True if barcoded run detected, False otherwise
    """
    samples = get_available_samples(main_dir)

    # Check if any sample starts with "barcode"
    for sample in samples:
        if sample.lower().startswith("barcode"):
            logging.info(f"Barcoded run detected (found sample: {sample})")
            return True

    return False


def get_sample_count(main_dir: str) -> int:
    """
    Get the number of samples detected (excluding "All Samples").

    Args:
        main_dir: Main nanometanf output directory

    Returns:
        Number of samples
    """
    samples = get_available_samples(main_dir)
    # Subtract 1 to exclude "All Samples"
    return len(samples) - 1 if len(samples) > 0 else 0
