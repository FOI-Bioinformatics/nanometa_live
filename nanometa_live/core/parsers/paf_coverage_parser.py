"""
PAF coverage parser for computing per-position genome coverage from minimap2 alignments.

Parses PAF (Pairwise mApping Format) files produced by minimap2 and computes
per-position depth arrays, breadth of coverage, and summary statistics suitable
for visualization in the validation tab.
"""

import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Safety limit: skip references larger than 500 MB to avoid excessive memory allocation.
MAX_GENOME_SIZE = 500_000_000


@dataclass
class CoverageData:
    """Per-position coverage computed from PAF alignments."""

    ref_name: str
    ref_length: int
    depth_array: np.ndarray  # shape (ref_length,), dtype uint32
    breadth: float = 0.0  # fraction of genome with depth >= 1
    mean_depth: float = 0.0
    median_depth: float = 0.0
    max_depth: int = 0
    positions_above_threshold: Dict[int, float] = field(default_factory=dict)
    # Amplicon-awareness: for full-length 16S / amplicon reads the alignments
    # concentrate in a short window of an otherwise large reference, so the
    # genome-relative ``breadth`` is misleadingly tiny. These describe the
    # covered region itself so the GUI can report "focused coverage" instead of
    # a false "low coverage" verdict (see app/components/coverage_plots.py).
    covered_bp: int = 0           # total positions with depth >= 1
    covered_start: int = -1       # first covered position (-1 if none)
    covered_end: int = -1         # last covered position (-1 if none)
    covered_span: int = 0         # covered_end - covered_start + 1
    local_breadth: float = 0.0    # covered_bp / covered_span (~1.0 for one tight locus)
    local_mean_depth: float = 0.0  # mean depth across COVERED positions only
    is_concentrated: bool = False  # amplicon-like: deep coverage over a tiny genome fraction

    # Concentrated (amplicon) coverage = only a tiny fraction of the reference is
    # covered, yet that covered material is reasonably deep. Keyed on
    # depth-over-covered rather than the contiguous span so it also fires for a
    # multi-copy 16S gene (the rrn operons of a genome sit megabases apart, so a
    # min..max span is misleading). Tuned so a 16S locus (single or multi-copy)
    # in a multi-Mb genome trips it while a partially-covered WGS genome does not.
    _CONCENTRATION_RATIO = 0.05      # covered fraction of the genome < 5%
    _CONCENTRATION_MIN_DEPTH = 10    # mean depth across covered positions
    _CONCENTRATION_MIN_COVERED_BP = 200

    def __post_init__(self):
        if self.depth_array is not None and len(self.depth_array) > 0:
            self.breadth = float(np.count_nonzero(self.depth_array) / self.ref_length)
            self.mean_depth = float(np.mean(self.depth_array))
            self.median_depth = float(np.median(self.depth_array))
            self.max_depth = int(np.max(self.depth_array))
            for threshold in (1, 5, 10, 20, 50):
                if threshold <= self.max_depth:
                    self.positions_above_threshold[threshold] = float(
                        np.sum(self.depth_array >= threshold) / self.ref_length
                    )

            covered = np.nonzero(self.depth_array)[0]
            self.covered_bp = int(covered.size)
            if self.covered_bp:
                self.covered_start = int(covered[0])
                self.covered_end = int(covered[-1])
                self.covered_span = self.covered_end - self.covered_start + 1
                self.local_breadth = float(self.covered_bp / self.covered_span)
                # mean depth where there IS coverage (robust to multi-locus gaps)
                self.local_mean_depth = float(np.mean(self.depth_array[covered]))
                self.is_concentrated = bool(
                    self.breadth <= self._CONCENTRATION_RATIO
                    and self.local_mean_depth >= self._CONCENTRATION_MIN_DEPTH
                    and self.covered_bp >= self._CONCENTRATION_MIN_COVERED_BP
                )


#: File versions (realpath, mtime_ns, size, inode) whose malformed lines have
#: been reported: ``parse_paf_coverage`` warns once per version, not once per
#: line on every parse (a real-time PAF is parsed for every MAPQ filter the
#: Validation page asks for). At most ``_MALFORMED_WARNED_MAX``, oldest out.
_malformed_warned: "OrderedDict[tuple, None]" = OrderedDict()
_malformed_lock = threading.Lock()
_MALFORMED_WARNED_MAX = 256

_SKIP_SHORT = "fewer than 12 columns"
_SKIP_NUMBER = "a non-integer numeric field"
_SKIP_COORDS = "invalid coordinates"


def clear_malformed_warnings() -> None:
    """Forget which file versions were warned about (run boundaries)."""
    with _malformed_lock:
        _malformed_warned.clear()


def _warn_malformed(paf_path: Path, version: tuple, skipped: Dict[str, int],
                    first_line: int) -> None:
    """One WARNING per file version naming how many lines were skipped and why."""
    with _malformed_lock:
        if version in _malformed_warned:
            return
        _malformed_warned[version] = None
        while len(_malformed_warned) > _MALFORMED_WARNED_MAX:
            _malformed_warned.popitem(last=False)
    reasons = ", ".join(f"{n} with {why}" for why, n in skipped.items())
    logger.warning(
        "Skipped %d malformed PAF line(s) in %s (first at line %d): %s",
        sum(skipped.values()), paf_path.name, first_line, reasons,
    )


def _read_alignments(fh, paf_path: Path, min_mapq: int):
    """(ref lengths, alignments passing ``min_mapq``, skipped counts by
    reason, first skipped line number, well-formed alignments below
    ``min_mapq``) of an open PAF."""
    ref_lengths: Dict[str, int] = {}
    alignments: list = []
    skipped: Dict[str, int] = {}
    first_skipped = 0
    below_mapq = 0
    for line_num, line in enumerate(fh, 1):
        parts = line.rstrip("\n").split("\t")
        reason = None
        if len(parts) < 12:
            reason = _SKIP_SHORT
        else:
            try:
                tname = parts[5]
                tlen = int(parts[6])
                tstart = int(parts[7])
                tend = int(parts[8])
                mapq = int(parts[11])
            except ValueError:
                reason = _SKIP_NUMBER
            else:
                if tstart < 0 or tend <= tstart or tend > tlen:
                    reason = _SKIP_COORDS
        if reason is not None:
            logger.debug("Skipping PAF line %d in %s: %s", line_num, paf_path.name, reason)
            skipped[reason] = skipped.get(reason, 0) + 1
            first_skipped = first_skipped or line_num
            continue
        if mapq < min_mapq:
            below_mapq += 1
            continue
        ref_lengths[tname] = tlen
        alignments.append((tname, tstart, tend))
    return ref_lengths, alignments, skipped, first_skipped, below_mapq


@dataclass(frozen=True)
class PafCoverage:
    """The coverage of a PAF per reference, and why an alignment was left
    out: ``below_mapq`` counts the well-formed alignments the MAPQ filter
    removed, ``kept`` the alignments that passed it (an alignment to a
    reference above ``MAX_GENOME_SIZE`` is kept and then not drawn)."""
    coverage: Dict[str, CoverageData]
    kept: int
    below_mapq: int


def parse_paf_coverage(
    paf_path: Path, min_mapq: int = 0
) -> Dict[str, CoverageData]:
    """
    Parse a PAF file and compute per-position coverage per reference
    (``read_paf_coverage``'s coverage).

    Args:
        paf_path: Path to PAF file.
        min_mapq: Minimum mapping quality to include (0 = no filter).

    Returns:
        Dict mapping reference name to CoverageData.
    """
    return read_paf_coverage(paf_path, min_mapq).coverage


def read_paf_coverage(paf_path: Path, min_mapq: int = 0) -> PafCoverage:
    """
    Parse a PAF file and compute per-position coverage per reference.

    Malformed lines are skipped and reported in one WARNING per file version
    (realpath, mtime_ns, size, inode), the per-line detail at DEBUG.

    Args:
        paf_path: Path to PAF file.
        min_mapq: Minimum mapping quality to include (0 = no filter).

    Returns:
        PafCoverage: the coverage per reference name and the counts of
        alignments kept and removed by the filter.
    """
    paf_path = Path(paf_path)
    try:
        st = paf_path.stat()
    except OSError:
        logger.warning("PAF file not found: %s", paf_path)
        return PafCoverage({}, 0, 0)
    version = (os.path.realpath(paf_path), st.st_mtime_ns, st.st_size, st.st_ino)

    with open(paf_path) as fh:
        ref_lengths, alignments, skipped, first_skipped, below_mapq = _read_alignments(
            fh, paf_path, min_mapq)
    if skipped:
        _warn_malformed(paf_path, version, skipped, first_skipped)

    if not alignments:
        logger.info("No alignments found in %s", paf_path)
        return PafCoverage({}, 0, below_mapq)

    # Allocate depth arrays, skipping references that exceed the safety limit
    depth_arrays: Dict[str, np.ndarray] = {}
    for rname, rlen in ref_lengths.items():
        if rlen > MAX_GENOME_SIZE:
            logger.warning(
                "Skipping reference %s (%d bp) in %s: exceeds maximum genome size (%d bp)",
                rname, rlen, paf_path.name, MAX_GENOME_SIZE,
            )
            continue
        depth_arrays[rname] = np.zeros(rlen, dtype=np.uint32)

    # Accumulate depth (skip alignments to references that were filtered out)
    for tname, tstart, tend in alignments:
        if tname in depth_arrays:
            depth_arrays[tname][tstart:tend] += 1

    # Build CoverageData objects
    results: Dict[str, CoverageData] = {}
    for rname, depth in depth_arrays.items():
        results[rname] = CoverageData(
            ref_name=rname,
            ref_length=ref_lengths[rname],
            depth_array=depth,
        )

    logger.info(
        "Parsed coverage for %d reference(s) from %s (%d alignments)",
        len(results),
        paf_path.name,
        len(alignments),
    )
    return PafCoverage(results, len(alignments), below_mapq)


def aggregate_contig_coverage(
    coverage_dict: Dict[str, CoverageData],
) -> CoverageData:
    """
    Aggregate per-contig CoverageData into a single concatenated view.

    For genomes assembled into multiple contigs, this concatenates all depth
    arrays and recomputes summary statistics over the whole genome.

    Args:
        coverage_dict: Dict mapping contig name to CoverageData (from parse_paf_coverage).

    Returns:
        Single CoverageData representing the full genome.
    """
    if not coverage_dict:
        return CoverageData(ref_name="(empty)", ref_length=0, depth_array=np.array([], dtype=np.uint32))

    if len(coverage_dict) == 1:
        return next(iter(coverage_dict.values()))

    # Sort contigs by name for deterministic ordering
    sorted_contigs = sorted(coverage_dict.values(), key=lambda c: c.ref_name)

    total_length = sum(c.ref_length for c in sorted_contigs)
    combined_depth = np.concatenate([c.depth_array for c in sorted_contigs])
    combined_name = f"{sorted_contigs[0].ref_name} (+{len(sorted_contigs) - 1} contigs)"

    return CoverageData(
        ref_name=combined_name,
        ref_length=total_length,
        depth_array=combined_depth,
    )




# --- Lightweight breadth summary (verdict path) ---------------------------
#
# parse_paf_coverage allocates a per-base depth array, which is right for the
# plots but too heavy for the verdict path: that runs for every (sample,
# taxid) on every poll. Merging intervals gives the same breadth and a local
# depth in O(n log n) with no big allocation.

#: Cached on (realpath, mtime_ns, size, min_mapq). Guarded by the lock
#: below: the verdict path and the validation tab both call paf_breadth from
#: different callback threads, and the eviction scan iterates the dict while
#: another thread may insert (audit 2026-11-06, 37).
_breadth_cache: Dict[tuple, "PafBreadth"] = {}
_breadth_cache_lock = threading.Lock()


@dataclass
class PafBreadth:
    """Genome-coverage summary computed without a per-base array."""
    ref_length: int = 0
    covered_bp: int = 0
    aligned_bp: int = 0

    @property
    def breadth(self) -> float:
        return self.covered_bp / self.ref_length if self.ref_length else 0.0

    @property
    def local_depth(self) -> float:
        """Mean depth across covered positions only."""
        return self.aligned_bp / self.covered_bp if self.covered_bp else 0.0

    @property
    def is_concentrated(self) -> bool:
        """Amplicon-like: a small share of the genome, deeply covered.

        Mirrors CoverageData's thresholds so the verdict and the plots agree
        on what counts as focused coverage.
        """
        return bool(
            self.breadth <= CoverageData._CONCENTRATION_RATIO
            and self.local_depth >= CoverageData._CONCENTRATION_MIN_DEPTH
            and self.covered_bp >= CoverageData._CONCENTRATION_MIN_COVERED_BP
        )


def paf_breadth(paf_path, min_mapq: int = 0) -> Optional["PafBreadth"]:
    """Merged-interval coverage summary for a PAF, or None if unreadable."""
    path = Path(paf_path)
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size, min_mapq)
    with _breadth_cache_lock:
        cached = _breadth_cache.get(key)
        if cached is not None:
            return cached
        # Round 3: PAFs are rewritten in place every realtime batch, so each
        # rewrite minted a fresh key and the old ones lived forever -- the
        # cache grew monotonically with pairs x batches (~135 MB after 200
        # batches). Evict this file's superseded versions before caching.
        for stale in [k for k in _breadth_cache
                      if k[0] == key[0] and k[3] == min_mapq and k != key]:
            _breadth_cache.pop(stale, None)

    # Intervals grouped per target sequence. A reference genome is usually
    # many sequences (chromosome + plasmids, or a draft assembly's contigs),
    # each with its own 0-based coordinate space. Pooling every interval into
    # one list and dividing by the longest contig over-counts breadth and can
    # exceed 1.0 (bug audit 2026-11-08, finding 4). Key by target name (col
    # 5), merge per contig, and divide by the summed length of the contigs
    # that appear -- the same per-reference approach parse_paf_coverage uses.
    per_ref: Dict[str, List[tuple]] = {}
    ref_lengths: Dict[str, int] = {}
    aligned = 0
    try:
        with open(path) as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 12:
                    continue
                try:
                    tname = parts[5]
                    tlen, tstart, tend = int(parts[6]), int(parts[7]), int(parts[8])
                    mapq = int(parts[11])
                except (ValueError, IndexError):
                    continue
                if mapq < min_mapq or tend <= tstart or tend > tlen:
                    continue
                per_ref.setdefault(tname, []).append((tstart, tend))
                ref_lengths[tname] = tlen
                aligned += tend - tstart
    except (OSError, UnicodeDecodeError):
        return None
    if not per_ref:
        return None

    covered = 0
    for intervals in per_ref.values():
        intervals.sort()
        cur_start, cur_end = intervals[0]
        for start, end in intervals[1:]:
            if start > cur_end:
                covered += cur_end - cur_start
                cur_start, cur_end = start, end
            elif end > cur_end:
                cur_end = end
        covered += cur_end - cur_start
    ref_len = sum(ref_lengths.values())

    result = PafBreadth(ref_length=ref_len, covered_bp=covered, aligned_bp=aligned)
    with _breadth_cache_lock:
        _breadth_cache[key] = result
    return result
