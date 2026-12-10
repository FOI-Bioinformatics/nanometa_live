"""
Validation data loaders for Nanometa Live.

Functions for loading BLAST and minimap2 validation results from
nanometanf output, supporting both aggregate JSON and legacy tabular formats.
"""

import json
import logging
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

from nanometa_live.core.parsers.blast_stats import parse_blast_stats_json
from nanometa_live.core.parsers.pair_files import (
    Pair, PairFile, newer_than_aggregate, pair_files)
from nanometa_live.core.taxonomy.validation_taxids import validation_taxids
from nanometa_live.core.utils.sample_detector import resolve_analysis_directory
from nanometa_live.core.utils.validation_levels import validation_level

# Upstream validation status -> dashboard status vocabulary.
_VALIDATION_STATUS_MAP = {"confirmed": "validated", "uncertain": "partial", "rejected": "failed"}


def _validation_rate(hit_rate: float) -> float:
    """Normalise a hit rate to a 0-100 percentage, rounded to one decimal.

    Values <= 1.0 are treated as fractions and scaled by 100; values
    already expressed as a percentage are passed through unchanged.
    """
    return round(hit_rate * 100 if hit_rate <= 1.0 else hit_rate, 1)


def _map_validation_status(status: str) -> str:
    """Map an upstream validation status onto the dashboard vocabulary."""
    return _VALIDATION_STATUS_MAP.get(status, status)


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


def load_blast_validation_data(
    main_dir: str,
    watchlist: List[Dict[str, Any]],
    sample: Optional[str] = None,
    *,
    taxids_are_ncbi: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """The validation results the Organisms page shows, by report taxid.

    Every organism with a result in ``<results>/validation/`` is there, by
    the taxid the pipeline checked it under, whether it is watched or not: a
    validation made on demand publishes there like the run itself. For all
    samples together the sample with the most reads checked stands for the
    organism. A watched organism (``watchlist``: ``taxid``, ``db_taxid``)
    without a result reads "no_data" once BLAST has run, under the taxids a
    result of its own could stand under (``validation_taxids``;
    ``taxids_are_ncbi`` says whether the loaded database's taxids are
    NCBI's).

    Each result holds ``total_reads``, ``validated_reads``,
    ``validation_rate`` (percent), ``status`` (``validated``, ``partial``,
    ``failed``, ``no_data``) and, for a minimap2 check, the same under
    ``minimap2_*`` names; ``blast_file_time`` and ``minimap2_file_time`` are
    when the method's own result file was written, where there is one.

    Cached (round 3): the standard mtime-cache idiom (epoch fast-path within
    one poll, path fingerprint across polls) makes an unchanged tick a
    zero-I/O hit. The watchlist's taxids are part of the key, so a watchlist
    edit can never be served from the previous entry. Returns per-call copies
    -- callers annotate the dicts.
    """
    from nanometa_live.core.utils.classification_loaders import (
        _sample_fingerprint_paths,
    )
    from nanometa_live.core.utils.loader_utils import (
        _mtime_cache_lookup, _store_mtime_cache,
    )

    main_dir = resolve_analysis_directory(main_dir)
    nodes = {int(e["db_taxid"]) for e in watchlist if e.get("db_taxid")}
    watched = tuple(sorted(c for c in (validation_taxids(
        counted=None, node=e.get("db_taxid"), ncbi=e.get("taxid"),
        taxids_are_ncbi=taxids_are_ncbi, others=nodes)
        for e in watchlist) if c))
    cache_key = f"blastval:{main_dir}:{sample}:{hash(watched)}"
    # The on-disk fallback's denominator is the sample's Kraken2 clade count,
    # so the entry depends on that sample's reports too: a report that
    # advances with no validation change must not serve the old rate
    # (finding 22). Sample-scoped, like the Kraken2 loader's own key.
    fingerprint_paths = [os.path.join(main_dir, "validation")]
    fingerprint_paths.extend(
        _sample_fingerprint_paths(os.path.join(main_dir, "kraken2"), sample))
    state, cached, fingerprint = _mtime_cache_lookup(cache_key, fingerprint_paths)
    if state == "hit":
        return {tid: dict(entry) for tid, entry in cached.items()}
    result = _load_blast_validation_data_uncached(main_dir, watched, sample)
    _store_mtime_cache(cache_key, fingerprint_paths, result, fingerprint=fingerprint)
    return {tid: dict(entry) for tid, entry in result.items()}


def _clade_reads(row) -> int:
    """A taxon's clade read count: ``cumul_reads``, else ``reads``.

    The pipeline validates the clade (``KreportTree.cladeOf``), so the
    denominator must be the clade too. The per-rank ``reads`` column is what
    was assigned directly at the node; on the documented *F. tularensis*
    report it is 3,406 against a clade of 9,602, and dividing the clade's
    validated reads by it gave 282% (audit 2026-11-06, finding 22).
    """
    for col in ("cumul_reads", "reads"):
        if col in row.index:
            try:
                value = row[col]
            except (KeyError, IndexError):
                continue
            if value is not None and value == value:  # not NaN
                return int(value)
    return 0


def _number(entry: Dict[str, Any], key: str) -> float:
    """The entry's figure; a JSON null and an absent field are 0."""
    return float(entry.get(key) or 0)


def _minimap2_fields(entry: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    """The minimap2 half of a result, from an aggregate entry that carries it
    beside BLAST's (``prefix`` "minimap2_") or from a check of its own (an
    aggregate entry or a ``*.minimap2_stats.json``)."""
    rate = _validation_rate(_number(entry, f"{prefix}hit_rate"))
    status = entry.get("minimap2_status" if prefix else "validation_status")
    return {
        "minimap2_validated_reads": int(_number(
            entry, "minimap2_mapped" if prefix else "mapped_reads")),
        "minimap2_validation_rate": rate,
        "minimap2_identity": _number(
            entry, "minimap2_identity" if prefix else "avg_identity"),
        "minimap2_avg_mapq": _number(entry, "avg_mapq"),
        "minimap2_status": status or validation_level(rate, True),
        # Its share is of the reads this check was given.
        "minimap2_total_reads": int(_number(
            entry, "kraken_reads" if "kraken_reads" in entry
            else "total_reads")),
    }


def _aggregate_result(entry: Dict[str, Any]) -> Dict[str, Any]:
    """One entry of ``validation_results.json``. An organism checked with
    minimap2 alone carries that check under the names a BLAST entry uses."""
    total = int(_number(entry, "kraken_reads"))
    if entry.get("validation_method") == "minimap2":
        return {"total_reads": total, "validated_reads": 0,
                "validation_rate": 0.0, "status": "no_data",
                "avg_identity": 0.0, **_minimap2_fields(entry)}
    result = {
        "total_reads": total,
        "validated_reads": int(_number(entry, "blast_hits")),
        "validation_rate": _validation_rate(_number(entry, "hit_rate")),
        "status": _map_validation_status(
            entry.get("validation_status") or "no_data"),
        "avg_identity": _number(entry, "avg_identity"),
    }
    if entry.get("minimap2_mapped") is not None:
        result.update(_minimap2_fields(entry, "minimap2_"))
    return result


def _aggregate_results(main_dir: str, sample: Optional[str]
                       ) -> Tuple[Optional[str], Dict[Pair, Dict[str, Any]]]:
    """The aggregate the pipeline wrote, None when there is none, and what it
    holds of ``sample`` or of all samples (None)."""
    found: Dict[Pair, Dict[str, Any]] = {}
    for folder in ("validation", "blast_validation"):
        path = os.path.join(main_dir, folder, "validation_results.json")
        try:
            with open(path, "r") as f:
                data = json.load(f)
            for sample_id, by_taxid in data.get("results", {}).items():
                if sample in (None, sample_id):
                    for number, entry in by_taxid.items():
                        found[sample_id, int(number)] = _aggregate_result(entry)
            return path, found
        except OSError:
            continue  # not written, or removed meanwhile
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            logging.warning("Unexpected content in the validation results "
                            "%s: %s", path, e)
            return path, found
    return None, found


def _hit_reads(path: str) -> int:
    """The distinct reads with a hit in the BLAST file ``path``."""
    try:
        with open(path, "r") as f:
            return len({line.strip().split("\t", 1)[0]
                        for line in f if line.strip()})
    except OSError:
        pass  # File was deleted or inaccessible
    except UnicodeDecodeError as e:
        logging.warning("BLAST file is not valid text %s: %s", path, e)
    return 0


def _blast_file_result(file: PairFile, clade_reads: Callable[[], int]
                       ) -> Dict[str, Any]:
    """A BLAST result from the pair's own files: the figures the pipeline
    wrote beside the hits or, without them, the reads with a hit of the
    reads Kraken2 assigned (``clade_reads``). That rate is clamped: a read
    set extracted from a superset of the denominator (an older report, a
    wider clade) must never read as more than fully validated."""
    stats = parse_blast_stats_json(file.stats) if file.stats else None
    if stats is not None and stats.get("blast_hits") is not None:
        return _aggregate_result({**stats, "kraken_reads": stats.get(
            "total_reads"), "validation_method": "blast"})
    total, validated = clade_reads(), _hit_reads(file.path)
    rate = min(validated / total * 100, 100.0) if total > 0 else 0.0
    return {"total_reads": total, "validated_reads": validated,
            "validation_rate": round(rate, 1),
            "status": validation_level(rate, True)}


def _minimap2_file_result(file: PairFile, held: Dict[str, Any]
                          ) -> Dict[str, Any]:
    """The minimap2 half of a result from the pair's stats file, empty when
    it cannot be read. ``held`` is what is known of the pair: without a
    BLAST check the organism's reads are the ones this check was given."""
    try:
        with open(file.path, "r") as f:
            fields = _minimap2_fields(json.load(f))
    except (OSError, ValueError, TypeError, AttributeError) as e:
        logging.warning("Unreadable minimap2 stats %s: %s", file.path, e)
        return {}
    if held.get("status", "no_data") == "no_data":
        fields["total_reads"] = fields["minimap2_total_reads"]
    return fields


#: A pair without a BLAST check; a minimap2 check is added to it.
_NO_BLAST = {"total_reads": 0, "validated_reads": 0, "validation_rate": 0.0,
             "status": "no_data"}


def _pair_results(main_dir: str, sample: Optional[str],
                  blast_dir: Optional[str]) -> Dict[Pair, Dict[str, Any]]:
    """The newest result of every pair, per method: the aggregate's, or the
    pair's own file where that is newer (``newer_than_aggregate``) or the
    aggregate holds none of the method. The aggregate holds only the method
    of the last validation, so a check with BLAST alone leaves the run's
    minimap2 result in its own file, and the other way round."""
    # Import here to avoid circular imports
    from nanometa_live.core.utils.classification_loaders import load_kraken_data

    aggregate, results = _aggregate_results(main_dir, sample)
    frames: Dict[str, Any] = {}

    def clade_reads(of: str, taxid: int) -> int:
        if of not in frames:
            frames[of] = load_kraken_data(main_dir, of)
        frame = frames[of]
        if frame is None or frame.empty:
            return 0
        row = frame[frame["taxid"] == taxid]
        return 0 if row.empty else _clade_reads(row.iloc[0])

    for method, folder in (
            ("blast", blast_dir),
            ("minimap2", os.path.join(main_dir, "validation", "minimap2"))):
        files = pair_files(folder, method, sample) if folder else {}
        newer = newer_than_aggregate(files, aggregate)
        for pair, file in files.items():
            held = results.get(pair, {})
            checked = (held.get("status", "no_data") != "no_data"
                       if method == "blast"
                       else "minimap2_validated_reads" in held)
            if pair in newer or not checked:
                own = (_blast_file_result(file, lambda: clade_reads(*pair))
                       if method == "blast"
                       else _minimap2_file_result(file, held))
                if own:
                    held = results[pair] = {**_NO_BLAST, **held, **own}
            if held:
                held[f"{method}_file_time"] = file.written
    return results


def _load_blast_validation_data_uncached(
    main_dir: str,
    watched: Tuple[Tuple[int, ...], ...],
    sample: Optional[str] = None
) -> Dict[int, Dict[str, Any]]:
    """``load_blast_validation_data``, read from the pipeline's files.
    ``watched`` holds the report taxids of each watched entry."""
    # nanometanf publishes to validation/blast/; the others are legacy names.
    blast_dir = next(
        (folder for folder in (
            os.path.join(main_dir, "validation", "blast"),
            os.path.join(main_dir, "blast_validation"),
            os.path.join(main_dir, "blast")) if os.path.exists(folder)), None)
    results: Dict[int, Dict[str, Any]] = {}
    for (_, taxid), result in _pair_results(
            main_dir, None if sample in (None, "All Samples") else sample,
            blast_dir).items():
        held = results.get(taxid)
        if held is None or result["total_reads"] > held["total_reads"]:
            results[taxid] = result
    if blast_dir is not None:
        for taxids in watched:
            if not any(taxid in results for taxid in taxids):
                results.update((taxid, dict(_NO_BLAST)) for taxid in taxids)
    return results
