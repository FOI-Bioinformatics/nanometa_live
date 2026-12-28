"""
Validation data loaders for Nanometa Live.

Both read the results of ``ValidationParser``, which finds and judges what
nanometanf published; nothing here opens a result file or decides a status.
"""

import os
from typing import Any, Dict, List, Mapping, Optional, Tuple

from nanometa_live.core.taxonomy.validation_taxids import validation_taxids
from nanometa_live.core.utils.sample_detector import resolve_analysis_directory
from nanometa_live.core.utils.validation_levels import badge_level


def load_validation_data(
    main_dir: str,
    sample: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Load unified validation data (BLAST and/or minimap2) from nanometanf output.

    Checks for results in priority order:
    1. validation/validation_results.json (nanometanf aggregate output)
    2. Per-(sample, taxid) *.blast.tsv tabular files (fallback)

    Args:
        main_dir: Main nanometanf output directory
        sample: Sample name to filter by, or None/"All Samples" for all

    Returns:
        List of ValidationResult.to_dict() entries with both BLAST and
        minimap2 results (each as a separate entry with validation_method field)
    """
    from nanometa_live.core.parsers.blast_validation_parser import ValidationParser

    main_dir = resolve_analysis_directory(main_dir)
    parser = ValidationParser(main_dir)

    filter_sample = None if (sample is None or sample == "All Samples") else sample
    results = parser.get_validation_results(sample=filter_sample)

    return [r.to_dict() for r in results]


#: A pair without a BLAST check; a minimap2 check is added to it.
_NO_BLAST = {"total_reads": 0, "validated_reads": 0, "validation_rate": 0.0,
             "status": "no_data"}


def load_blast_validation_data(
    main_dir: str,
    watchlist: List[Dict[str, Any]],
    sample: Optional[str] = None,
    *,
    taxids_are_ncbi: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """The validation results the Organisms page shows, by report taxid.

    They are the results of the Validation page (the shared parser's), with
    its figures and its status in the badge's words (``badge_level``), so the
    two pages agree whatever files a result comes from. Every organism with a
    result is there, by the taxid the pipeline checked it under, whether it
    is watched or not. For all samples together the sample with the most
    reads checked stands for the organism, the first by name of equals. A
    watched organism (``watchlist``: ``taxid``, ``db_taxid``) without a
    result reads "no_data" once BLAST has run, under the taxids a result of
    its own could stand under (``validation_taxids``; ``taxids_are_ncbi``
    says whether the loaded database's taxids are NCBI's).

    Each result holds the ``sample`` it is of, ``total_reads``,
    ``validated_reads``, ``validation_rate`` (percent), ``status``
    (``validated``, ``partial``, ``failed``, ``no_data``) and, for a minimap2
    check, the same and ``avg_mapq`` under ``minimap2_*`` names.
    ``total_reads`` is 0 where the files do not say how many reads were
    checked.

    The parser keeps its results until a file changes, so this keeps none.
    """
    # Import here to avoid circular imports
    from nanometa_live.core.parsers.blast_validation_parser import (
        get_validation_parser)

    main_dir = resolve_analysis_directory(main_dir)
    pairs: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for result in get_validation_parser(main_dir).get_validation_results(
            sample=None if sample in (None, "All Samples") else sample):
        method = ("minimap2" if result.validation_method == "minimap2"
                  else "blast")
        pairs.setdefault((result.sample_id, result.taxid), {}).setdefault(
            method, result)

    deepest: Dict[int, Tuple[str, int]] = {}
    for pair in sorted(pairs):
        held = deepest.get(pair[1])
        if held is None or _reads(pairs[pair]) > _reads(pairs[held]):
            deepest[pair[1]] = pair
    found = {taxid: _organism_result(pair[0], pairs[pair])
             for taxid, pair in deepest.items()}

    # nanometanf publishes to validation/blast/; the others are legacy names.
    if any(os.path.isdir(os.path.join(main_dir, *folder)) for folder in (
            ("validation", "blast"), ("blast_validation",), ("blast",))):
        nodes = {int(e["db_taxid"]) for e in watchlist if e.get("db_taxid")}
        for entry in watchlist:
            taxids = validation_taxids(
                counted=None, db_taxid=entry.get("db_taxid"),
                ncbi=entry.get("taxid"), taxids_are_ncbi=taxids_are_ncbi,
                others=nodes)
            if not any(taxid in found for taxid in taxids):
                found.update((taxid, dict(_NO_BLAST)) for taxid in taxids)
    return found


def _reads(checks: Mapping[str, Any]) -> int:
    """The reads a pair was checked with: BLAST's, else minimap2's."""
    blast = checks.get("blast")
    return (blast if blast is not None and blast.status_display != "no_data"
            else checks.get("minimap2", blast)).total_reads


def _organism_result(sample: str, checks: Mapping[str, Any]) -> Dict[str, Any]:
    """One pair's results (``blast``, ``minimap2``) as one record."""
    found = {"sample": sample, **_NO_BLAST, "total_reads": _reads(checks)}
    blast, minimap2 = checks.get("blast"), checks.get("minimap2")
    if blast is not None:
        found.update(_figures(blast))
    if minimap2 is not None:
        found.update({f"minimap2_{key}": value
                      for key, value in _figures(minimap2).items()},
                     minimap2_avg_mapq=minimap2.avg_mapq or 0.0)
    return found


def _figures(result: Any) -> Dict[str, Any]:
    """One ``ValidationResult`` as the badge shows it."""
    return {
        "total_reads": result.total_reads,
        "validated_reads": result.validated_reads,
        "validation_rate": round(result.percent_validated, 1),
        "status": badge_level(result.status_display),
        # Set only for a BLAST check of a random subsample.
        "reads_available": getattr(result, "reads_available", None),
    }
