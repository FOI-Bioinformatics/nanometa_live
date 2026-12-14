"""Individual-file BLAST stats parsing.

The counterpart to ``minimap2_stats.py``. nanometanf publishes per-(sample,
taxid) BLAST results as
``validation/blast/<sample>_taxid<tid>.blast_stats.json`` alongside the
``.blast.tsv`` (see ``modules/local/blastn_validation/main.nf``), carrying
``total_reads``, ``blast_hits``, ``hit_rate``, ``avg_identity`` and
``avg_coverage``.

Only the TSV was read before, and the TSV holds hits without the read count
they were measured against. The denominator was backfilled from the aggregate
``validation_results.json`` -- which in a realtime run is not written until
session end -- so for most of a run every BLAST result carried
``total_reads=0``. ``determine_status`` then falls through to UNCERTAIN
("Low Confidence") no matter how clean the evidence: measured on a tree with
40 hits of 50 reads at 99% identity, BLAST rendered 0.0% / Low Confidence
while minimap2 on the same reads rendered 96% / CONFIRMED.

``ValidationResult`` is imported lazily to avoid a circular import with
``blast_validation_parser``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Container, Dict, List, Optional, Set, Tuple

from nanometa_live.core.utils.loader_utils import (
    StabilitySkips, _is_file_settled)

logger = logging.getLogger(__name__)


def parse_blast_stats_json(filepath: Path) -> Optional[dict]:
    """Read one ``*.blast_stats.json`` into a plain dict.

    Returns ``None`` when the file is unreadable or carries no usable taxid,
    so a malformed sidecar degrades to the previous TSV-only behaviour rather
    than losing the result.
    """
    try:
        with open(filepath, "r") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Unreadable BLAST stats %s: %s", filepath, exc)
        return None
    try:
        int(data.get("taxid"))
    except (TypeError, ValueError):
        logger.warning("BLAST stats missing/invalid taxid: %s", filepath)
        return None
    return data


def collect_blast_stats(validation_dir: Optional[Path]) -> Dict[Tuple[str, int], dict]:
    """Map ``(sample_id, taxid)`` to its BLAST stats dict.

    Scanned from the same directory the ``.blast.tsv`` files come from, so a
    sidecar is only used for a pair whose TSV is also being read.
    """
    out: Dict[Tuple[str, int], dict] = {}
    if validation_dir is None or not validation_dir.is_dir():
        return out
    for stats_file in sorted(validation_dir.glob("*.blast_stats.json")):
        data = parse_blast_stats_json(stats_file)
        if not data:
            continue
        try:
            key = (str(data.get("sample_id", "")), int(data.get("taxid")))
        except (TypeError, ValueError):
            continue
        out[key] = data
    return out


def apply_blast_stats(result, stats: Optional[dict]):
    """Enrich a TSV-derived BLAST result with its stats sidecar.

    Fills only what the TSV cannot know -- the read count the hits were
    measured against and the coverage figure -- then recomputes the status,
    which depends on the denominator. Values already present on the result
    (identity from the TSV, which is per-alignment and more precise) are kept.
    """
    if not stats:
        return result
    total = int(stats.get("total_reads", 0) or 0)
    available = int(stats.get("reads_available", 0) or 0)
    if stats.get("subsampled") and 0 < total < available:
        # BLAST checked a random subsample (nanometanf's blast_max_reads):
        # its hits are of those reads, which are the denominator, whatever
        # a sibling result says the organism has.
        result.total_reads = total
        result.reads_available = available
        result.percent_validated = min(
            100.0, result.validated_reads / total * 100)
    elif total > 0 and not result.total_reads:
        result.total_reads = total
        if result.total_reads:
            result.percent_validated = (
                result.validated_reads / result.total_reads * 100)
    if not result.coverage_breadth:
        result.coverage_breadth = float(stats.get("avg_coverage", 0.0) or 0.0)
    if not result.percent_identity_mean:
        result.percent_identity_mean = float(stats.get("avg_identity", 0.0) or 0.0)
    # The TSV has no species column; the sidecar may name it.
    if not getattr(result, "species", "") and stats.get("species"):
        result.species = str(stats["species"])
    result.status = result.determine_status()
    return result


def collect_blast_results(
    folders: List[Path], existing: List, seen: Set[Tuple[str, int, str]],
    newer: Container[Tuple[str, int, str]], skips: StabilitySkips,
    parse: Callable[..., Any],
) -> List:
    """The BLAST results of the ``*.blast.tsv`` files in ``folders`` that
    ``seen`` does not hold yet (their keys are added to it).

    The counterpart of ``minimap2_stats.collect_minimap2_results``. A
    minimap2 entry for the same pair does not block a hit file: that coarse
    (sample, taxid) dedup hid BLAST on disk. ``newer`` holds the pairs whose
    files are newer than the aggregate.
    """
    # Backfill the Kraken2 denominator from a sibling result for the same
    # pair (typically the aggregate's minimap2 entry, whose total_reads is
    # kraken_reads). A blast.tsv alone carries no total, and parsing it with
    # total_reads=0 leaves the supporting fraction unquantified.
    totals: Dict[Tuple[str, int], int] = {}
    for r in existing:
        if r.total_reads > 0:
            totals.setdefault((r.sample_id, r.taxid), r.total_reads)
    # Per-pair BLAST stats sidecars carry the read count the hits were
    # measured against; the TSV cannot. Without them a realtime run (no
    # aggregate yet) gave every BLAST result total_reads=0 and a status of
    # UNCERTAIN -- "Low Confidence" for perfectly clean evidence.
    stats: Dict[Tuple[str, int], dict] = {}
    for folder in folders:
        stats.update(collect_blast_stats(folder))

    out: List = []
    for tsv in (f for folder in folders for f in sorted(folder.glob("*.blast.tsv"))):
        # sample_taxid562.blast.tsv; the bare number is the legacy naming.
        stem = tsv.stem.replace("_blast", "").replace(".blast", "")
        sample, _, number = stem.rpartition("_")
        if not sample:
            continue
        try:
            taxid = int(number.removeprefix("taxid"))
        except ValueError:
            continue
        pair, key = (sample, taxid), (sample, taxid, "blast")
        if key in seen:
            continue
        # A check that confirmed nothing leaves an empty hit file, which never
        # counts as stable; the figures beside it say it was made. Waiting for
        # it showed no result until the aggregate was written, and kept the
        # parser from remembering any.
        nothing = (pair in stats and not stats[pair].get("blast_hits")
                   and _is_file_settled(str(tsv)))
        # A file still being written undercounts qseqids, so validated_reads
        # drops and a CONFIRMED organism transiently flips to UNCERTAIN. Skip
        # it this poll -- the pair appears one tick later instead, which is
        # invisible (round 3).
        if not nothing and not skips.is_stable(str(tsv)):
            continue
        # Reads of an earlier check are no denominator for a newer one.
        result = parse(tsv, sample, taxid,
                       total_reads=0 if key in newer else totals.get(pair, 0))
        apply_blast_stats(result, stats.get(pair))
        out.append(result)
        seen.add(key)
    return out
