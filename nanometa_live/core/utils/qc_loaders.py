"""
QC data loaders for Nanometa Live.

Functions for loading quality control statistics from fastp, NanoPlot,
and seqkit outputs, with support for sample filtering and aggregation.
"""

import glob
import json
import logging
import os
import re
import pandas as pd
from typing import Any, Dict, List, Optional

from nanometa_live.core.utils.canonical_loaders import load_canonical_qc_stats
from nanometa_live.core.utils.sample_detector import (
    get_available_samples,
    resolve_analysis_directory
)
from nanometa_live.core.utils.loader_utils import (
    _get_cache_key,
    _get_parse_lock,
    _mtime_cache_lookup,
    _store_mtime_cache,
    _is_file_stable,
    StabilitySkips,
)


def _validate_fastp_json(fastp_data: Dict, filepath: str) -> bool:
    """Check that a parsed FASTP JSON contains the expected structure.

    Returns True if the required keys are present, False otherwise.
    Logs a warning when the file appears truncated or malformed.
    """
    summary = fastp_data.get("summary")
    if not isinstance(summary, dict):
        logging.warning("FASTP file missing 'summary' key (truncated?): %s", filepath)
        return False
    if "before_filtering" not in summary:
        logging.warning("FASTP file missing 'summary.before_filtering' (truncated?): %s", filepath)
        return False
    if "after_filtering" not in summary:
        logging.warning("FASTP file missing 'summary.after_filtering' (truncated?): %s", filepath)
        return False
    return True


def _empty_fastp_stats() -> Dict[str, int]:
    """Return empty FASTP statistics dictionary."""
    return {
        'total_reads_before': 0,
        'total_reads_after': 0,
        'total_bases_before': 0,
        'total_bases_after': 0,
        'passed_filter': 0,
        'low_quality': 0,
        'too_short': 0,
        'too_many_N': 0,
        'q30_rate_after': 0.0,
    }


def _find_sample_files(directory: str, sample: str, extensions: List[str]) -> List[str]:
    """Glob a sample's flat and batch-suffixed files for each extension.

    For each extension, matches ``<sample>.<ext>`` followed by the
    companions the pipeline writes, ``<sample>_batch<N>.<ext>`` and
    ``<sample>_chunk<N>.<ext>``, preserving that order. A bare
    ``<sample>_*`` also took a sibling sample ("NTC" matched "NTC_2",
    "sample_A" matched "sample_A_rep1") and summed its reads in.
    """
    companion = re.compile(
        r"^" + re.escape(sample) + r"_(?:batch|chunk)\d+\.")
    files: List[str] = []
    for ext in extensions:
        files.extend(glob.glob(os.path.join(directory, f"{sample}.{ext}")))
        files.extend(
            f for f in sorted(glob.glob(os.path.join(directory, f"{sample}_*.{ext}")))
            if companion.match(os.path.basename(f))
        )
    return files


def _aggregate_fastp_files(
    fastp_files: List[str], skips: Optional[StabilitySkips] = None
) -> Dict[str, Any]:
    """Aggregate FASTP statistics across one or more fastp.json files.

    Stable files are parsed and validated; unstable, malformed, or
    unreadable files are skipped. The q30 rate is recomputed from the
    accumulated post-filtering q30 and total bases. A stability skip is
    recorded on ``skips`` so the caller knows the total is transient.
    """
    aggregated_stats = _empty_fastp_stats()
    acc_q30_bases = 0
    if skips is None:
        skips = StabilitySkips()

    for fastp_file in fastp_files:
        try:
            if not skips.is_stable(fastp_file):
                logging.debug(f"Skipping unstable file: {fastp_file}")
                continue

            with open(fastp_file, 'r') as f:
                fastp_data = json.load(f)

            if not _validate_fastp_json(fastp_data, fastp_file):
                continue

            summary = fastp_data.get("summary", {})
            before = summary.get("before_filtering", {})
            after = summary.get("after_filtering", {})
            filtering = fastp_data.get("filtering_result", {})

            aggregated_stats['total_reads_before'] += before.get("total_reads", 0)
            aggregated_stats['total_reads_after'] += after.get("total_reads", 0)
            aggregated_stats['total_bases_before'] += before.get("total_bases", 0)
            aggregated_stats['total_bases_after'] += after.get("total_bases", 0)
            aggregated_stats['passed_filter'] += filtering.get("passed_filter_reads", 0)
            aggregated_stats['low_quality'] += filtering.get("low_quality_reads", 0)
            aggregated_stats['too_short'] += filtering.get("too_short_reads", 0)
            aggregated_stats['too_many_N'] += filtering.get("too_many_N_reads", 0)
            acc_q30_bases += after.get("q30_bases", 0)

        except json.JSONDecodeError as e:
            logging.warning(f"Malformed JSON in {fastp_file}: {e}")
            continue
        except OSError as e:
            logging.error(f"Error reading {fastp_file}: {e}")
            continue

    total_bases_after = aggregated_stats['total_bases_after']
    if total_bases_after > 0:
        aggregated_stats['q30_rate_after'] = acc_q30_bases / total_bases_after
    return aggregated_stats


def _empty_nanoplot_stats() -> Dict[str, Any]:
    """Return empty NanoPlot statistics dictionary."""
    return {
        'mean_read_length': 0.0,
        'mean_read_quality': 0.0,
        'median_read_length': 0.0,
        'median_read_quality': 0.0,
        'number_of_reads': 0,
        'read_length_n50': 0,
        'total_bases': 0,
        'source': 'none'
    }


def load_fastp_per_sample(main_dir: str) -> List[Dict[str, Any]]:
    """Return per-sample FASTP after-filtering stats with file mtime.

    Each dict carries the data the QC tab's "processed reads over time"
    plot needs: ``{"sample", "mtime", "reads_after", "bases_after"}``.
    Backed by the shared mtime cache so concurrent QC callbacks share
    one parse per tick instead of each opening every fastp JSON
    independently. Closes P1-T01 from
    ``docs/audit-2026-04-28-throughput-gui.md``.

    Args:
        main_dir: Main nanometanf output directory.

    Returns:
        List of {sample, mtime, reads_after, bases_after} dicts. Empty
        list when ``main_dir/fastp`` does not exist.
    """
    main_dir = resolve_analysis_directory(main_dir)
    fastp_dir = os.path.join(main_dir, "fastp")
    if not os.path.exists(fastp_dir):
        return []

    mtime_key = f"fastp_per_sample:{main_dir}"
    state, cached, fingerprint = _mtime_cache_lookup(mtime_key, [fastp_dir])
    if state == "hit":
        return list(cached)

    skips = StabilitySkips()
    rows: List[Dict[str, Any]] = []
    for fastp_file in glob.glob(os.path.join(fastp_dir, "*.fastp.json")):
        try:
            if not skips.is_stable(fastp_file):
                continue
            with open(fastp_file, "r") as f:
                payload = json.load(f)
            after = payload.get("summary", {}).get("after_filtering", {})
            reads = int(after.get("total_reads", 0))
            if reads <= 0:
                continue
            rows.append({
                "sample": os.path.basename(fastp_file).replace(".fastp.json", ""),
                "mtime": os.path.getmtime(fastp_file),
                "reads_after": reads,
                "bases_after": int(after.get("total_bases", 0)),
            })
        except (json.JSONDecodeError, OSError, KeyError, ValueError) as exc:
            logging.debug(f"load_fastp_per_sample skipping {fastp_file}: {exc}")
            continue

    # A row skipped for instability returns once the window passes, which
    # changes no mtime: the reduced list must not be cached (finding 10).
    if not skips.skipped:
        _store_mtime_cache(mtime_key, [fastp_dir], list(rows), fingerprint=fingerprint)
    return rows


def load_fastp_card_payloads(
    main_dir: str, sample: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Reduced fastp payloads for the QC cards, mtime-cached.

    Carries exactly what the base-quality and read-statistics cards read:
    the ``summary`` block and the read1 mean quality curve. The cards used
    to glob the fastp dir and ``json.load`` every report inline on every
    tick (2 x S parses at S barcodes); this shares one parse per change.

    Sample scoping matches the historical card fix: ``None``/"All Samples"
    means every report; anything else matches ``<sample>.fastp.json``
    exactly, so barcode1 does not pick up barcode10's report.
    """
    main_dir = resolve_analysis_directory(main_dir)
    fastp_dir = os.path.join(main_dir, "fastp")
    if not os.path.exists(fastp_dir):
        return []

    mtime_key = f"fastp_cards:{_get_cache_key(main_dir, sample)}"
    state, cached, fingerprint = _mtime_cache_lookup(mtime_key, [fastp_dir])
    if state == "hit":
        return list(cached)
    skips = StabilitySkips()

    if sample is None or sample == "All Samples":
        files = sorted(glob.glob(os.path.join(fastp_dir, "*.fastp.json")))
    else:
        exact = os.path.join(fastp_dir, f"{sample}.fastp.json")
        files = [exact] if os.path.isfile(exact) else []

    payloads: List[Dict[str, Any]] = []
    for fastp_file in files:
        try:
            if not skips.is_stable(fastp_file):
                continue
            with open(fastp_file, "r") as f:
                payload = json.load(f)
            payloads.append({
                "summary": payload.get("summary", {}),
                "read1_after_filtering": {
                    "quality_curves": {
                        "mean": payload.get("read1_after_filtering", {})
                        .get("quality_curves", {}).get("mean", []),
                    },
                },
            })
        except (json.JSONDecodeError, OSError, KeyError, TypeError) as exc:
            logging.debug(
                f"load_fastp_card_payloads skipping {fastp_file}: {exc}")
            continue

    if not skips.skipped:
        _store_mtime_cache(mtime_key, [fastp_dir], list(payloads), fingerprint=fingerprint)
    return payloads


def load_fastp_data(main_dir: str, sample: Optional[str] = None) -> Dict[str, Any]:
    """
    Load FASTP statistics for specific sample or all samples.

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name, or None/"All Samples" for aggregated data

    Returns:
        Dictionary with aggregated FASTP statistics:
        {
            'total_reads_before': int,
            'total_reads_after': int,
            'total_bases_before': int,
            'total_bases_after': int,
            'passed_filter': int,
            'low_quality': int,
            'too_short': int,
            'too_many_N': int
        }
    """
    # Auto-resolve to analysis directory if needed
    main_dir = resolve_analysis_directory(main_dir)

    # Try canonical format first (waterfall pattern)
    if sample is not None and sample != "All Samples":
        canonical = load_canonical_qc_stats(main_dir, sample)
        if canonical is not None:
            logging.debug("Using canonical QC stats for %s", sample)
            return canonical

    fastp_dir = os.path.join(main_dir, "fastp")

    if not os.path.exists(fastp_dir):
        logging.debug(f"FASTP directory not found: {fastp_dir}")
        return _empty_fastp_stats()

    # Fast mtime-based check: skip parsing if fastp directory is unchanged
    fastp_cache_key = _get_cache_key(main_dir, sample)
    mtime_key = f"fastp:{fastp_cache_key}"
    state, mtime_cached, fingerprint = _mtime_cache_lookup(mtime_key, [fastp_dir])
    if state == "hit":
        logging.debug(f"Mtime cache hit for FASTP data: {fastp_cache_key}")
        return mtime_cached.copy() if isinstance(mtime_cached, dict) else mtime_cached

    if sample is None or sample == "All Samples":
        # Aggregate all samples
        fastp_files = glob.glob(os.path.join(fastp_dir, "*.fastp.json"))

        if not fastp_files:
            logging.warning("No FASTP files found")
            return _empty_fastp_stats()
    else:
        # Load specific sample - may have multiple batch files to combine
        fastp_files = _find_sample_files(fastp_dir, sample, ["fastp.json"])

        if not fastp_files:
            logging.warning(f"No FASTP files found for sample {sample}")
            return _empty_fastp_stats()

    skips = StabilitySkips()
    aggregated_stats = _aggregate_fastp_files(fastp_files, skips)
    # In batch mode the last fastp JSON written lands inside the stability
    # window of the poll that first sees it; cached, the reduced total
    # stayed until something else changed under fastp/ (finding 10).
    if not skips.skipped:
        _store_mtime_cache(mtime_key, [fastp_dir], aggregated_stats.copy(),
                           fingerprint=fingerprint)
    return aggregated_stats


def load_batch_stats(main_dir: str, sample: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Load real-time batch statistics, optionally filtered by sample.

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name to filter by, or None/"All Samples" for all batches

    Returns:
        List of batch statistics dictionaries
    """
    batch_stats_dir = os.path.join(main_dir, "realtime_batch_stats")

    if not os.path.exists(batch_stats_dir):
        logging.warning(f"Batch statistics directory not found: {batch_stats_dir}")
        return []

    batch_files = sorted(glob.glob(os.path.join(batch_stats_dir, "batch_*.json")))

    if not batch_files:
        logging.warning("No batch statistics files found")
        return []

    all_batches = []

    for batch_file in batch_files:
        try:
            if not _is_file_stable(batch_file):
                logging.debug(f"Skipping unstable batch file: {batch_file}")
                continue

            with open(batch_file, 'r') as f:
                batch_data = json.load(f)

            all_batches.append(batch_data)

        except json.JSONDecodeError as e:
            logging.warning(f"Malformed JSON in {batch_file}: {e}")
            continue
        except OSError as e:
            logging.error(f"Error reading {batch_file}: {e}")
            continue

    return all_batches


def load_nanoplot_stats(main_dir: str, sample: Optional[str] = None) -> Dict[str, Any]:
    """
    Load NanoPlot statistics for quality metrics, with seqkit fallback.

    nanometanf produces: nanoplot/<sample>/NanoStats.txt or nanoplot/NanoStats.txt
    Falls back to seqkit stats when NanoPlot data is unavailable.

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name, or None/"All Samples" for aggregated data

    Returns:
        Dictionary with quality statistics:
        {
            'mean_read_length': float,
            'mean_read_quality': float,
            'median_read_length': float,
            'median_read_quality': float,
            'number_of_reads': int,
            'read_length_n50': int,
            'total_bases': int,
            'source': str  # 'nanoplot' or 'seqkit'
        }
    """
    nanoplot_dir = os.path.join(main_dir, "nanoplot")

    # Mtime cache, same idiom as the fastp/seqkit loaders in this file.
    # This was the one loader without it, and the dashboard calls it
    # per sample per tick plus twice more for the quality estimate
    # (round-2 audit, 2026-08-22).
    mtime_key = f"nanoplot:{_get_cache_key(main_dir, sample)}"
    fingerprint = None
    if os.path.exists(nanoplot_dir):
        state, cached, fingerprint = _mtime_cache_lookup(mtime_key, [nanoplot_dir])
        if state == "hit":
            return cached.copy() if isinstance(cached, dict) else cached

    nanostats_files = []

    if os.path.exists(nanoplot_dir):
        # Find NanoStats.txt files
        if sample is None or sample == "All Samples":
            # Look for NanoStats.txt in subdirectories or root
            for pattern in [
                os.path.join(nanoplot_dir, "*/NanoStats.txt"),
                os.path.join(nanoplot_dir, "NanoStats.txt")
            ]:
                nanostats_files.extend(glob.glob(pattern))
        else:
            # Look for sample-specific NanoStats. Each path is listed once:
            # "<sample>/NanoStats.txt" used to be listed a second time with a
            # slash, which summed the one file twice (doubled reads and
            # bases) and dropped its N50 as that of a pool.
            sample_patterns = [
                os.path.join(nanoplot_dir, sample, "NanoStats.txt"),
                os.path.join(nanoplot_dir, f"{sample}_NanoStats.txt"),
            ]
            for pattern in sample_patterns:
                if os.path.exists(pattern):
                    nanostats_files.append(pattern)

    if not nanostats_files:
        # Fall back to seqkit stats when NanoPlot data unavailable
        logging.debug("No NanoStats.txt files found, falling back to seqkit")
        return _load_seqkit_as_nanoplot_stats(main_dir, sample)

    # Parse and aggregate stats
    aggregated = _empty_nanoplot_stats()
    file_count = 0
    # Read-weighted accumulator for mean quality. The mean read length is
    # recovered exactly from total_bases / total_reads. A simple average of
    # per-sample means would badly mis-weight samples with very different read
    # counts (e.g. a 10-read sample dragging a 10,000-read sample's mean).
    quality_weighted_sum = 0.0

    for stats_file in nanostats_files:
        try:
            stats = _parse_nanostats_file(stats_file)
            if stats:
                file_count += 1
                reads = stats.get('number_of_reads', 0)
                aggregated['number_of_reads'] += reads
                aggregated['total_bases'] += stats.get('total_bases', 0)
                quality_weighted_sum += stats.get('mean_read_quality', 0) * reads
                aggregated['read_length_n50'] = max(
                    aggregated['read_length_n50'],
                    stats.get('read_length_n50', 0)
                )
        except (FileNotFoundError, PermissionError, OSError) as e:
            logging.warning(f"Cannot read NanoStats file {stats_file}: {e}")
            continue
        except (ValueError, KeyError, TypeError) as e:
            logging.warning(f"Malformed NanoStats file {stats_file}: {e}")
            continue

    # Recover read-weighted means from the summed totals.
    total_reads = aggregated['number_of_reads']
    if total_reads > 0:
        aggregated['mean_read_length'] = aggregated['total_bases'] / total_reads
        aggregated['mean_read_quality'] = quality_weighted_sum / total_reads
    if file_count > 0:
        aggregated['source'] = 'nanoplot'
    if file_count > 1:
        # The N50 of pooled reads is not derivable from per-sample N50s;
        # the largest of them (from any sample, however few reads it had)
        # was reported as the run's N50.
        aggregated['read_length_n50'] = None

    _store_mtime_cache(mtime_key, [nanoplot_dir], dict(aggregated),
                       fingerprint=fingerprint)
    return aggregated


def _parse_nanostats_file(filepath: str) -> Dict[str, Any]:
    """
    Parse a NanoStats.txt file.

    Args:
        filepath: Path to NanoStats.txt file

    Returns:
        Dictionary with parsed statistics
    """
    stats = _empty_nanoplot_stats()

    try:
        with open(filepath, 'r') as f:
            content = f.read()

        # Parse key metrics from NanoStats format
        # Note: Numbers may have comma separators (e.g., "3,911.7")
        patterns = {
            'mean_read_length': r'Mean read length:\s*([\d,]+\.?\d*)',
            'mean_read_quality': r'Mean read quality:\s*([\d,]+\.?\d*)',
            'median_read_length': r'Median read length:\s*([\d,]+\.?\d*)',
            'median_read_quality': r'Median read quality:\s*([\d,]+\.?\d*)',
            'number_of_reads': r'Number of reads:\s*([\d,]+\.?\d*)',
            'read_length_n50': r'Read length N50:\s*([\d,]+\.?\d*)',
            'total_bases': r'Total bases:\s*([\d,]+\.?\d*)'
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                value = match.group(1).replace(',', '')
                if key in ['mean_read_length', 'mean_read_quality',
                           'median_read_length', 'median_read_quality']:
                    stats[key] = float(value)
                else:
                    stats[key] = int(float(value))

        return stats

    except (FileNotFoundError, PermissionError, OSError) as e:
        logging.warning(f"Cannot read NanoStats file {filepath}: {e}")
        return _empty_nanoplot_stats()
    except (ValueError, TypeError) as e:
        logging.warning(f"Malformed NanoStats file {filepath}: {e}")
        return _empty_nanoplot_stats()


def summarize_seqkit_rows(seqkit_df: pd.DataFrame) -> Dict[str, Any]:
    """Pool seqkit stats rows (one per sample or batch) into one summary.

    Mean length is total bases over total reads. Mean quality, Q20/Q30 and
    GC are per-base figures and are weighted by ``sum_len``, as nanometanf's
    seqkit merge weights them. N50 and the median of pooled reads cannot be
    derived from per-row values, so they are returned only for a single row
    and are ``None`` otherwise: the largest or the mean of several N50s is
    not an N50. Plain column means, which this replaces at four sites, let
    a 10-read sample count as much as a 1,000-read one.
    """
    def col(name):
        if name not in seqkit_df.columns:
            return None
        return pd.to_numeric(seqkit_df[name], errors="coerce").fillna(0)

    num_seqs, sum_len = col("num_seqs"), col("sum_len")
    total_reads = int(num_seqs.sum()) if num_seqs is not None else 0
    total_bases = int(sum_len.sum()) if sum_len is not None else 0

    def base_weighted(name):
        values = col(name)
        if values is None:
            return None
        if sum_len is not None and total_bases > 0:
            return float((values * sum_len).sum() / total_bases)
        return float(values.mean()) if len(values) else None

    if total_reads > 0 and total_bases > 0:
        mean_length = total_bases / total_reads
    else:
        avg = col("avg_len")
        mean_length = float(avg.mean()) if avg is not None and len(avg) else 0.0

    # A single row's N50 and median are its own, unless that row is a sum
    # of batches: the GUI's batch aggregate leaves them None, and
    # nanometanf's SEQKIT_MERGE_STATS row (<sample>.cumulative.fastq.gz)
    # fills them from the mean, which is not a measurement.
    single = len(seqkit_df) == 1
    if single and "file" in seqkit_df.columns:
        if ".cumulative." in str(seqkit_df["file"].iloc[0]):
            single = False

    def single_value(name, cast):
        if not single or name not in seqkit_df.columns:
            return None
        value = pd.to_numeric(seqkit_df[name].iloc[0], errors="coerce")
        return None if pd.isna(value) else cast(value)

    min_len, max_len = col("min_len"), col("max_len")
    return {
        "total_reads": total_reads,
        "total_bases": total_bases,
        "mean_length": float(mean_length),
        "mean_quality": base_weighted("AvgQual"),
        "q20_percent": base_weighted("Q20(%)"),
        "q30_percent": base_weighted("Q30(%)"),
        "gc_percent": base_weighted("GC(%)"),
        "n50": single_value("N50", int),
        "median_length": single_value("Q2", float),
        "min_length": int(min_len.min()) if min_len is not None and len(min_len) else 0,
        "max_length": int(max_len.max()) if max_len is not None and len(max_len) else 0,
    }


def _load_seqkit_as_nanoplot_stats(main_dir: str, sample: Optional[str] = None) -> Dict[str, Any]:
    """
    Load seqkit statistics and convert to NanoPlot-compatible format.

    This is a fallback when NanoPlot data is unavailable (e.g., nanopore pipelines
    using chopper for QC instead of NanoPlot).

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name, or None/"All Samples" for aggregated data

    Returns:
        Dictionary with quality statistics in NanoPlot format
    """
    seqkit_df = load_seqkit_stats(main_dir, sample)

    if seqkit_df.empty:
        logging.debug("No seqkit data available for fallback")
        return _empty_nanoplot_stats()

    # Pooled, weighted summary; N50 and median are None for several rows.
    summary = summarize_seqkit_rows(seqkit_df)
    mean_quality = summary["mean_quality"] or 0.0

    logging.debug(f"Seqkit fallback: {summary['total_reads']} reads, "
                  f"{summary['total_bases']} bases, Q={mean_quality:.1f}")

    return {
        'mean_read_length': summary["mean_length"],
        'mean_read_quality': mean_quality,
        'median_read_length': summary["median_length"],
        'median_read_quality': mean_quality,  # Seqkit doesn't provide median quality
        'number_of_reads': summary["total_reads"],
        'read_length_n50': summary["n50"],
        'total_bases': summary["total_bases"],
        'source': 'seqkit',
        # Additional seqkit-specific metrics
        'q20_percent': summary["q20_percent"] or 0.0,
        'q30_percent': summary["q30_percent"] or 0.0,
        'gc_percent': summary["gc_percent"] or 0.0,
    }


def _is_incremental_seqkit_layout(
    seqkit_dir: str, sample: Optional[str] = None
) -> bool:
    """
    Detect whether seqkit output uses the v1.5 incremental streaming layout.

    In incremental mode each batch is published as a separate TSV under
    ``seqkit/<sample>/batch_stats/`` and the merged cumulative file
    (``seqkit/<sample>.tsv``) is only written by ``SEQKIT_MERGE_STATS`` at
    end-of-stream. Under realtime + timeout shutdown the merge step does
    not run, so the GUI sees only the per-batch TSVs and must aggregate
    them itself. The presence of ``<sample>/batch_stats/*.tsv`` together
    with the absence of the flat ``<sample>.tsv`` is the canonical marker
    of this state.

    Args:
        seqkit_dir: Path to the ``seqkit/`` output directory.
        sample: Optional sample name. When provided, only that sample's
            subdirectory is inspected; otherwise any sample with a
            ``batch_stats/`` directory is sufficient evidence.

    Returns:
        True when at least one sample has ``<sample>/batch_stats/*.tsv``
        but no flat ``<sample>.tsv`` companion.
    """
    if not os.path.isdir(seqkit_dir):
        return False

    samples_to_check: List[str]
    if sample is not None and sample != "All Samples":
        samples_to_check = [sample]
    else:
        try:
            samples_to_check = [
                entry for entry in os.listdir(seqkit_dir)
                if os.path.isdir(os.path.join(seqkit_dir, entry))
            ]
        except OSError:
            return False

    for sample_name in samples_to_check:
        batch_stats_dir = os.path.join(seqkit_dir, sample_name, "batch_stats")
        if not os.path.isdir(batch_stats_dir):
            continue
        try:
            has_batch_tsv = any(
                entry.endswith(".tsv")
                for entry in os.listdir(batch_stats_dir)
            )
        except OSError:
            continue
        if not has_batch_tsv:
            continue
        flat_tsv = os.path.join(seqkit_dir, f"{sample_name}.tsv")
        if not os.path.exists(flat_tsv):
            return True
    return False


def _seqkit_fingerprint_paths(seqkit_dir: str, sample: Optional[str]) -> List[str]:
    """Paths whose state determines one cached seqkit result.

    Scoped per sample for the same reason as the Kraken2 equivalent: the
    cache key is per sample, so a directory-wide fingerprint would both cost
    a full walk per lookup and invalidate every sample whenever any one of
    them advanced.
    """
    if sample is None or sample == "All Samples":
        return [seqkit_dir]
    return [
        os.path.join(seqkit_dir, sample),          # batch_stats/ lives here
        os.path.join(seqkit_dir, f"{sample}.tsv"),  # flat merged output
    ]


def load_seqkit_stats(main_dir: str, sample: Optional[str] = None) -> pd.DataFrame:
    """
    Load seqkit sequence statistics (used when QC tool is chopper).

    Results are memoised against the mtime of the sample's own seqkit files.
    Without it this loader re-globbed and re-parsed every TSV on each call,
    and it is called once per sample from ``get_sample_statistics_summary``
    as well as twice directly per poll.

    The loader supports two upstream layouts:

    1. Flat ``seqkit/<sample>.tsv`` (the end-of-stream output of
       ``SEQKIT_MERGE_STATS``).
    2. Incremental ``seqkit/<sample>/batch_stats/*.tsv`` (streaming mode).
       Each TSV is a single-batch snapshot; the merged cumulative file is
       only published at end-of-stream, so a realtime run that hits the
       configured timeout exposes only the per-batch files. In that state
       the loader sums ``num_seqs`` and ``sum_len`` across batches and
       recomputes the quality metrics as a per-base weighted average,
       mirroring the SEQKIT_MERGE_STATS Python script in the nanometanf
       pipeline.

    Layout (1) is read directly. Layout (2) is detected via
    ``_is_incremental_seqkit_layout`` and aggregated per sample.

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name, or None/"All Samples" for aggregated data

    Returns:
        DataFrame with seqkit statistics. One row per sample in the
        incremental case; one row per source TSV otherwise.
    """
    seqkit_dir = os.path.join(main_dir, "seqkit")

    if not os.path.exists(seqkit_dir):
        logging.debug(f"Seqkit directory not found: {seqkit_dir}")
        return pd.DataFrame()

    mtime_key = f"seqkit:{_get_cache_key(main_dir, sample)}"
    fingerprint_paths = _seqkit_fingerprint_paths(seqkit_dir, sample)
    state, cached, _ = _mtime_cache_lookup(mtime_key, fingerprint_paths)
    if state == "hit":
        return cached

    # The pages of every open tab ask for this at once after a change; the
    # first builds it and the others take its answer.
    with _get_parse_lock(mtime_key):
        state, cached, fingerprint = _mtime_cache_lookup(
            mtime_key, fingerprint_paths)
        if state == "hit":
            return cached
        skips = StabilitySkips()
        result = _load_seqkit_stats_uncached(
            main_dir, seqkit_dir, sample, skips)
        # A batch TSV skipped inside its stability window is summed once the
        # window passes, which changes no mtime: a total built without it
        # must not enter the mtime cache (finding 10).
        if not skips.skipped:
            _store_mtime_cache(mtime_key, fingerprint_paths, result,
                               fingerprint=fingerprint)
        return result


def _load_seqkit_stats_uncached(
    main_dir: str, seqkit_dir: str, sample: Optional[str],
    skips: Optional[StabilitySkips] = None,
) -> pd.DataFrame:
    """Read and aggregate seqkit TSVs, bypassing the mtime cache."""
    incremental = _is_incremental_seqkit_layout(seqkit_dir, sample)

    if sample is None or sample == "All Samples":
        # Load all flat TSV files
        tsv_files = glob.glob(os.path.join(seqkit_dir, "*.tsv"))
    else:
        # Load the specific sample's flat TSV(s)
        tsv_files = _find_sample_files(seqkit_dir, sample, ["tsv"])

    if incremental:
        incremental_df = _load_seqkit_incremental(seqkit_dir, sample, skips)
        if not incremental_df.empty:
            if tsv_files:
                # A flat TSV exists for some samples but not the incremental
                # one; combine those rows with the aggregated row(s) so all
                # samples are represented.
                flat_df = _read_seqkit_tsvs(tsv_files)
                if not flat_df.empty:
                    return pd.concat(
                        [flat_df, incremental_df], ignore_index=True
                    )
            return incremental_df

    if not tsv_files:
        logging.debug("No seqkit TSV files found")
        return pd.DataFrame()

    return _read_seqkit_tsvs(tsv_files)


def _read_seqkit_tsvs(tsv_files: List[str]) -> pd.DataFrame:
    """Read and concatenate flat seqkit TSV files."""
    all_stats = []
    for tsv_file in tsv_files:
        try:
            df = pd.read_csv(tsv_file, sep='\t')
            # Add sample column from filename
            sample_name = os.path.basename(tsv_file).replace('.tsv', '')
            df['sample'] = sample_name
            all_stats.append(df)
        except (FileNotFoundError, PermissionError, OSError) as e:
            logging.warning(f"Cannot read seqkit file {tsv_file}: {e}")
            continue
        except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as e:
            logging.warning(f"Malformed seqkit file {tsv_file}: {e}")
            continue

    if not all_stats:
        return pd.DataFrame()

    return pd.concat(all_stats, ignore_index=True)


def _sample_batch_row(batch_stats_dir: str, sample_name: str,
                      skips: Optional[StabilitySkips]
                      ) -> Optional[Dict[str, Any]]:
    """The summed row of one sample's batch TSVs, None without reads.

    Kept until a file of this folder changes, so a new batch sums its own
    sample again and not every sample's batches (96 barcodes of 60 batches:
    5,760 rows for each arriving file, 2026-12-24). A sum that left out a
    file inside its stability window is not kept, and marks ``skips``.
    """
    key = f"seqkit-row:{batch_stats_dir}"
    state, cached, fingerprint = _mtime_cache_lookup(key, [batch_stats_dir])
    if state == "hit":
        return cached
    # Round 3: batch TSVs are immutable once stable, so each is parsed
    # through the per-file cache -- a new batch costs one read_csv
    # instead of re-reading every batch of every sample (measured
    # 2,414 reads / 19.6 s per incremental tick at 24x100 before).
    # The cache owns the stability/error handling this loop used to.
    from nanometa_live.core.utils.seqkit_batch_cache import load_batch_frame
    own_skips = StabilitySkips()
    per_batch: List[pd.DataFrame] = []
    for batch_file in sorted(glob.glob(os.path.join(batch_stats_dir, "*.tsv"))):
        df = load_batch_frame(batch_file)
        if df is None:
            # The cache returns None for an unstable file and for a
            # corrupt one alike; only the former heals without a
            # rewrite, so only it marks the result transient.
            own_skips.is_stable(batch_file)
            continue
        per_batch.append(df)
    row = _aggregate_seqkit_batches(per_batch, sample_name) if per_batch else None
    if not own_skips.skipped:
        _store_mtime_cache(key, [batch_stats_dir], row, fingerprint=fingerprint)
    elif skips is not None:
        skips.skipped = True
    return row


def _load_seqkit_incremental(
    seqkit_dir: str, sample: Optional[str] = None,
    skips: Optional[StabilitySkips] = None,
) -> pd.DataFrame:
    """
    Aggregate per-batch seqkit TSVs into a single cumulative row per sample.

    The aggregation logic mirrors the SEQKIT_MERGE_STATS module in the
    nanometanf pipeline (modules/local/seqkit_merge_stats/main.nf):

    * ``num_seqs``, ``sum_len``, ``sum_gap``, ``sum_n`` are summed.
    * ``min_len`` is the minimum across batches that actually contributed
      reads (empty batches reporting ``min_len = 0`` are ignored).
    * ``max_len`` is the maximum across batches.
    * ``avg_len`` is recomputed as ``sum_len / num_seqs``.
    * ``Q20(%)``, ``Q30(%)``, ``AvgQual`` and ``GC(%)`` are recomputed as
      per-base weighted averages (weighted by ``sum_len``).
    * ``Q1``, ``Q2``, ``Q3``, ``N50`` and ``N50_num`` are taken from the
      batch when only one contributed reads and are otherwise None: the
      read-length distribution is not preserved in summed stats. (The
      upstream module approximates them from the mean; the GUI treats its
      merged row as unknown too, see summarize_seqkit_rows.)

    Args:
        seqkit_dir: Path to the ``seqkit/`` output directory.
        sample: Optional sample to restrict aggregation to.

    Returns:
        DataFrame with one row per sample. Empty when no batch files
        could be read.
    """
    if sample is not None and sample != "All Samples":
        sample_dirs = [sample]
    else:
        try:
            sample_dirs = [
                entry for entry in os.listdir(seqkit_dir)
                if os.path.isdir(os.path.join(seqkit_dir, entry))
            ]
        except OSError:
            return pd.DataFrame()

    rows: List[Dict[str, Any]] = []
    for sample_name in sample_dirs:
        # The flat merged TSV is authoritative for a sample once it exists:
        # SEQKIT_MERGE_STATS refreshes it on the same cadence that publishes
        # the per-batch files, so the two coexist for the whole run. Summing
        # batch_stats for a sample the flat file already covers made the
        # All-Samples concat count merged samples twice.
        if os.path.isfile(os.path.join(seqkit_dir, f"{sample_name}.tsv")):
            continue
        batch_stats_dir = os.path.join(
            seqkit_dir, sample_name, "batch_stats"
        )
        if not os.path.isdir(batch_stats_dir):
            continue
        aggregated = _sample_batch_row(batch_stats_dir, sample_name, skips)
        if aggregated is not None:
            rows.append(aggregated)

    if not rows:
        return pd.DataFrame()

    return pd.DataFrame(rows)


def _aggregate_seqkit_batches(
    per_batch: List[pd.DataFrame], sample_name: str
) -> Optional[Dict[str, Any]]:
    """Sum a list of single-row seqkit batch frames into a cumulative row.

    Mirrors the per-base weighted aggregation used by the upstream
    SEQKIT_MERGE_STATS module so the GUI's view of an interrupted
    realtime run matches a completed one.
    """
    total_num_seqs = 0
    total_sum_len = 0
    total_sum_gap = 0
    total_sum_n = 0
    contributing_min_lens: List[int] = []
    contributing_rows: List[Any] = []
    max_len = 0
    weighted_q20 = 0.0
    weighted_q30 = 0.0
    weighted_avgqual = 0.0
    weighted_gc = 0.0

    file_label = ""
    fmt_label = ""
    type_label = ""

    def _safe_int(value: Any) -> int:
        try:
            return int(value)
        except (ValueError, TypeError):
            return 0

    def _safe_float(value: Any) -> float:
        try:
            return float(str(value).replace('%', ''))
        except (ValueError, TypeError):
            return 0.0

    for df in per_batch:
        row = df.iloc[0]
        num_seqs = _safe_int(row.get('num_seqs', 0))
        sum_len = _safe_int(row.get('sum_len', 0))
        sum_gap = _safe_int(row.get('sum_gap', 0))
        sum_n = _safe_int(row.get('sum_n', 0))
        this_min = _safe_int(row.get('min_len', 0))
        this_max = _safe_int(row.get('max_len', 0))

        total_num_seqs += num_seqs
        total_sum_len += sum_len
        total_sum_gap += sum_gap
        total_sum_n += sum_n

        # Empty batches (num_seqs == 0) report min_len = 0; skip them so
        # the cumulative min_len reflects only batches that contributed
        # reads, matching the upstream merge module.
        if num_seqs > 0:
            contributing_min_lens.append(this_min)
            max_len = max(max_len, this_max)
            contributing_rows.append(row)

        weighted_q20 += _safe_float(row.get('Q20(%)', 0)) * sum_len
        weighted_q30 += _safe_float(row.get('Q30(%)', 0)) * sum_len
        weighted_avgqual += _safe_float(row.get('AvgQual', 0)) * sum_len
        weighted_gc += _safe_float(row.get('GC(%)', 0)) * sum_len

        if not file_label:
            file_label = str(row.get('file', f"{sample_name}.fastq.gz"))
            fmt_label = str(row.get('format', 'FASTQ'))
            type_label = str(row.get('type', 'DNA'))

    if total_num_seqs == 0:
        return None

    avg_len = total_sum_len / total_num_seqs if total_num_seqs > 0 else 0.0
    final_q20 = weighted_q20 / total_sum_len if total_sum_len > 0 else 0.0
    final_q30 = weighted_q30 / total_sum_len if total_sum_len > 0 else 0.0
    final_avgqual = (
        weighted_avgqual / total_sum_len if total_sum_len > 0 else 0.0
    )
    final_gc = weighted_gc / total_sum_len if total_sum_len > 0 else 0.0

    min_len = min(contributing_min_lens) if contributing_min_lens else 0

    # Quartiles and N50 describe a read-length distribution that summed
    # batch stats do not preserve. One contributing batch keeps its own
    # measured values; several leave them unknown (None). They used to be
    # filled from the mean (N50 = avg_len, Q1/Q3 = 0.75x / 1.5x avg_len) and
    # were displayed as measurements.
    distribution = {key: None for key in ("Q1", "Q2", "Q3", "N50", "N50_num")}
    if len(contributing_rows) == 1:
        only = contributing_rows[0]
        for key in distribution:
            value = pd.to_numeric(only.get(key), errors="coerce")
            distribution[key] = None if pd.isna(value) else value
        if distribution["N50"] is not None:
            distribution["N50"] = int(distribution["N50"])

    return {
        'file': file_label,
        'format': fmt_label,
        'type': type_label,
        'num_seqs': total_num_seqs,
        'sum_len': total_sum_len,
        'min_len': min_len,
        'avg_len': round(avg_len, 1),
        'max_len': max_len,
        'Q1': distribution["Q1"],
        'Q2': distribution["Q2"],
        'Q3': distribution["Q3"],
        'sum_gap': total_sum_gap,
        'N50': distribution["N50"],
        'N50_num': distribution["N50_num"],
        'Q20(%)': round(final_q20, 2),
        'Q30(%)': round(final_q30, 2),
        'AvgQual': round(final_avgqual, 2),
        'GC(%)': round(final_gc, 2),
        'sum_n': total_sum_n,
        'sample': sample_name,
    }


def _kraken_classification_counts(kraken_df: pd.DataFrame) -> tuple:
    """Return (classified, unclassified, total) derived from a Kraken2 report.

    Uses the root and unclassified rows' ``cumul_reads`` values, matching the
    Stage Strip's ``get_classification_stats`` logic so every QC surface
    reports the same read total for the same report. ``total`` is None when
    no report was read (no frame, or an empty one): a count of 0 then is not
    a measurement. The two other counts are 0 in that case.
    """
    if kraken_df is None or kraken_df.empty or 'name' not in kraken_df.columns:
        return 0, 0, None

    names = kraken_df['name'].astype(str).str.strip()
    root_mask = names == 'root'
    unclass_mask = names == 'unclassified'

    classified = (
        int(kraken_df.loc[root_mask, 'cumul_reads'].iloc[0])
        if root_mask.any() else 0
    )
    unclassified = (
        int(kraken_df.loc[unclass_mask, 'cumul_reads'].iloc[0])
        if unclass_mask.any() else 0
    )
    return classified, unclassified, classified + unclassified


def _rate(part: int, total: Optional[int]) -> float:
    """``part`` as a percentage of ``total``, one decimal; 0 without reads."""
    return round(part / total * 100, 1) if total else 0


def _qc_tool_measures(main_dir: str, sample: str, single_sample: bool,
                      aggregate_nanoplot) -> Dict[str, Any]:
    """The QC tool's figures for one sample: fastp's, else NanoPlot's (with
    its SeqKit fallback). ``qc_reads`` is None when neither counted reads;
    ``mean_quality`` is None when not measured."""
    out = {'qc_reads': None, 'total_bases': 0, 'pass_rate': None,
           'mean_quality': None, 'n50': 0}
    fastp_stats = load_fastp_data(main_dir, sample)
    reads_before = fastp_stats.get('total_reads_before', 0)
    reads_after = fastp_stats.get('total_reads_after', 0)
    if reads_after > 0:
        out.update(qc_reads=reads_after,
                   total_bases=fastp_stats.get('total_bases_after', 0),
                   pass_rate=(round(reads_after / reads_before * 100, 1)
                              if reads_before > 0 else 0))
        # fastp reports no mean read quality. The cell used to show
        # 10 + 25 * q30_rate, a formula labelled as a measurement; it
        # stays blank for a fastp run (live test 2026-11-24).
        return out
    # NanoPlot stats (used when chopper is the QC tool). Single-sample mode
    # only: NanoPlot output is not per-sample there, so the aggregate IS
    # this sample's stats. With more than one sample the substitution
    # showed the whole run's combined reads/bases/N50 as one zero-read
    # barcode's own row -- a failed barcode, or a negative control,
    # rendered with the run totals (audit 2026-08-16, finding L11).
    nanoplot_stats = load_nanoplot_stats(main_dir, sample)
    if nanoplot_stats.get('number_of_reads', 0) == 0 and single_sample:
        nanoplot_stats = aggregate_nanoplot()
    if nanoplot_stats.get('number_of_reads', 0) > 0:
        quality = nanoplot_stats.get('mean_read_quality', 0) or 0
        out.update(qc_reads=nanoplot_stats['number_of_reads'],
                   total_bases=nanoplot_stats.get('total_bases', 0),
                   # None, not "N/A": the grid types the column as numeric
                   # and rendered the string as "Invalid Number".
                   mean_quality=round(quality, 1) if quality > 0 else None,
                   n50=nanoplot_stats.get('read_length_n50') or 0)
    return out


def _horizon_counts(main_dir: str, sample: str) -> Dict[str, Any]:
    """Kraken2 counts of one sample on its two horizons.

    Cumulative: the cumulative report, else the standard per-sample report,
    else the highest-numbered batch (``load_kraken_data``). Latest batch:
    the highest-numbered batch report (``load_kraken_latest_batch``, which
    builds no unreadable-reports list). ``kraken_reads_latest`` is that
    load's own total (None when it read no report); the ``*_latest`` counts
    take the cumulative ones when it gives no reads and the cumulative
    horizon has some (batch-mode runs, or runs that have only emitted a
    single consolidated report), as Dash's table shows them.
    """
    from nanometa_live.core.utils import classification_loaders as cl

    cumul_df = cl.load_kraken_data(main_dir, sample)
    c_cumul, u_cumul, t_cumul = _kraken_classification_counts(cumul_df)
    # When the sample has no batch reports and no cumulative report, both
    # horizons resolve to the same standard report: reuse the parsed frame.
    if cl.latest_batch_equals_cumulative(main_dir, sample):
        latest_df = cumul_df
    else:
        latest_df = cl.load_kraken_latest_batch(main_dir, sample)
    c_latest, u_latest, own_latest = _kraken_classification_counts(latest_df)
    t_latest = own_latest
    if not t_latest and t_cumul:
        c_latest, u_latest, t_latest = c_cumul, u_cumul, t_cumul
    return {'classified_cumul': c_cumul, 'unclassified_cumul': u_cumul,
            'kraken_reads_cumul': t_cumul,
            'classified_latest': c_latest, 'unclassified_latest': u_latest,
            'kraken_reads_latest': own_latest, 'reads_latest': t_latest or 0}


def _sample_statistics(main_dir: str, sample: str, single_sample: bool,
                       aggregate_nanoplot) -> Dict[str, Any]:
    """The measures of one sample; see ``sample_statistics_records``."""
    qc = _qc_tool_measures(main_dir, sample, single_sample, aggregate_nanoplot)
    k = _horizon_counts(main_dir, sample)
    t_cumul, t_latest = k['kraken_reads_cumul'], k['reads_latest']
    # The filtered reads: the Kraken2 total when it has reads, else the QC
    # tool's count (the filter feeds Kraken2 in the pipeline order).
    reads_cumul = t_cumul if t_cumul else (qc['qc_reads'] or t_cumul or 0)
    rate_cumul = _rate(k['classified_cumul'], t_cumul)
    return {
        'sample': sample,
        'base_pairs': qc['total_bases'],
        'pass_rate': qc['pass_rate'] if qc['pass_rate'] is not None else "N/A",
        'mean_quality': qc['mean_quality'],
        'n50': qc['n50'] if qc['n50'] > 0 else "N/A",
        'qc_reads': qc['qc_reads'],
        **k,
        # Cumulative horizon (since run start)
        'reads_cumul': reads_cumul,
        'classified_rate_cumul_num': rate_cumul,
        # Latest batch horizon
        'classified_rate_latest_num': _rate(k['classified_latest'], t_latest),
        # Delta = reads added since the previous batch; equal to the latest
        # batch total (the whole run when the horizons coincide).
        'reads_delta': t_latest,
        # Flat names (cumulative), read by CSV exports and older tests.
        'reads': reads_cumul,
        'classified': k['classified_cumul'],
        'unclassified': k['unclassified_cumul'],
        'classified_rate_num': rate_cumul,
        'unclassified_rate': _rate(k['unclassified_cumul'], t_cumul),
    }


def sample_statistics_records(main_dir: str) -> List[Dict[str, Any]]:
    """The measures of every sample of ``get_available_samples``, in its
    order ("All Samples" skipped), for the per-sample QC table.

    Measures only: the table's status, bands and texts are decided in
    ``viewmodels/qc_table.py``. A count that was not measured is None in
    ``qc_reads`` (no fastp or NanoPlot count), ``kraken_reads_cumul`` and
    ``kraken_reads_latest`` (no Kraken2 report read); the older columns
    keep their 0 for it, and a rate without Kraken2 reads is 0 there.
    ``reads_latest`` and the latest rate fall back to the cumulative counts
    when the latest batch gives no reads (``_horizon_counts``);
    ``kraken_reads_latest`` does not.
    """
    # Auto-resolve to analysis directory if needed
    main_dir = resolve_analysis_directory(main_dir)
    samples = [s for s in get_available_samples(main_dir) if s != "All Samples"]

    # Aggregate NanoPlot/seqkit fallback, resolved lazily and at most once.
    # This used to be called from inside the per-sample loop, where each call
    # re-read every sample's stats files -- quadratic in the sample count on
    # the seqkit path, which has no loader cache of its own.
    _aggregate: List[Dict[str, Any]] = []

    def aggregate_nanoplot_stats() -> Dict[str, Any]:
        if not _aggregate:
            _aggregate.append(load_nanoplot_stats(main_dir, None))
        return _aggregate[0]

    single_sample = len(samples) == 1
    return [_sample_statistics(main_dir, s, single_sample,
                               aggregate_nanoplot_stats) for s in samples]


def get_sample_statistics_summary(main_dir: str) -> pd.DataFrame:
    """``sample_statistics_records`` as a DataFrame, one row per sample.

    Every Kraken2-derived count is reported on two time horizons:
    ``*_cumul`` (since run start; matches the Stage Strip, Dashboard and
    Organism tab) and ``*_latest`` (the latest batch only). Columns:
    sample, base_pairs, pass_rate, mean_quality, n50, qc_reads,
    classified_cumul, unclassified_cumul, kraken_reads_cumul, reads_cumul,
    classified_rate_cumul_num, classified_latest, unclassified_latest,
    kraken_reads_latest, reads_latest, classified_rate_latest_num,
    reads_delta, and the flat cumulative names reads, classified,
    unclassified, classified_rate_num, unclassified_rate.
    """
    return pd.DataFrame(sample_statistics_records(main_dir))


def get_qc_stats(main_dir: str, sample: Optional[str] = None) -> Dict[str, Any]:
    """
    Get QC statistics from available sources (fastp, seqkit, or nanoplot).

    This is a unified interface that tries multiple sources and returns
    the best available data.

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name, or None/"All Samples" for aggregated data

    Returns:
        Dictionary with unified QC statistics
    """
    # Try canonical format first (waterfall pattern)
    if sample is not None and sample != "All Samples":
        canonical = load_canonical_qc_stats(main_dir, sample)
        if canonical is not None:
            logging.debug("Using canonical QC stats via get_qc_stats for %s", sample)
            return {
                'source': 'canonical',
                'total_reads': canonical.get('total_reads_after', 0),
                'total_bases': canonical.get('total_bases_after', 0),
                'reads_before_filter': canonical.get('total_reads_before', 0),
                'pass_rate': (canonical['total_reads_after'] /
                             canonical['total_reads_before'] * 100
                             if canonical.get('total_reads_before', 0) > 0 else 0),
                'low_quality': canonical.get('low_quality', 0),
                'too_short': canonical.get('too_short', 0),
                **canonical,
            }

    # Try fastp first
    fastp_stats = load_fastp_data(main_dir, sample)
    if fastp_stats.get('total_reads_before', 0) > 0:
        return {
            'source': 'fastp',
            'total_reads': fastp_stats['total_reads_after'],
            'total_bases': fastp_stats['total_bases_after'],
            'reads_before_filter': fastp_stats['total_reads_before'],
            'pass_rate': (fastp_stats['total_reads_after'] /
                         fastp_stats['total_reads_before'] * 100
                         if fastp_stats['total_reads_before'] > 0 else 0),
            'low_quality': fastp_stats['low_quality'],
            'too_short': fastp_stats['too_short'],
            **fastp_stats
        }

    # Try seqkit (used with chopper)
    seqkit_df = load_seqkit_stats(main_dir, sample)
    if not seqkit_df.empty:
        summary = summarize_seqkit_rows(seqkit_df)
        return {
            'source': 'seqkit',
            'total_reads': summary["total_reads"],
            'total_bases': summary["total_bases"],
            'avg_read_length': summary["mean_length"],
            'min_read_length': summary["min_length"],
            'max_read_length': summary["max_length"],
            'q20_percent': summary["q20_percent"] or 0.0,
            'q30_percent': summary["q30_percent"] or 0.0,
            'avg_quality': summary["mean_quality"] or 0.0,
            'n50': summary["n50"],
        }

    # Try nanoplot
    nanoplot_stats = load_nanoplot_stats(main_dir, sample)
    if nanoplot_stats.get('number_of_reads', 0) > 0:
        return {
            'source': 'nanoplot',
            'total_reads': nanoplot_stats['number_of_reads'],
            'total_bases': nanoplot_stats['total_bases'],
            'avg_read_length': nanoplot_stats['mean_read_length'],
            'mean_quality': nanoplot_stats['mean_read_quality'],
            'read_length_n50': nanoplot_stats['read_length_n50'],
            **nanoplot_stats
        }

    # No data available
    return {'source': 'none', 'total_reads': 0, 'total_bases': 0}
