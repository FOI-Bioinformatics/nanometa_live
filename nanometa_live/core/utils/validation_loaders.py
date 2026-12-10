"""
Validation data loaders for Nanometa Live.

Functions for loading BLAST and minimap2 validation results from
nanometanf output, supporting both aggregate JSON and legacy tabular formats.
"""

import json
import re
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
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


#: One result file of a (sample, taxid) pair. The bare number is the legacy
#: naming; nanometanf writes ``_taxid<number>``.
_PAIR_FILE_RE = {
    "blast": re.compile(r"^(.+)_(?:taxid)?(\d+)\.blast\.tsv$"),
    "minimap2": re.compile(r"^(.+)_(?:taxid)?(\d+)\.minimap2_stats\.json$"),
}


def _pair_files(folder: str, method: str, sample: Optional[str]
                ) -> Dict[int, List[Tuple[str, str]]]:
    """{taxid: (sample, path) pairs} of the method's result files in
    ``folder``, of one sample or of all (None). One directory listing: two
    globs per watchlist entry enumerated the whole folder each time
    (round 3)."""
    index: Dict[int, List[Tuple[str, str]]] = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return index
    for name in sorted(names):
        m = _PAIR_FILE_RE[method].match(name)
        if m and sample in (None, m.group(1)):
            index.setdefault(int(m.group(2)), []).append(
                (m.group(1), os.path.join(folder, name)))
    return index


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
    without a result reads "no_data" once BLAST has run, under its database
    taxid and, where the loaded database's taxids are NCBI's
    (``taxids_are_ncbi``), under its NCBI taxid.

    Each result holds ``total_reads``, ``validated_reads``,
    ``validation_rate`` (percent), ``status`` (``validated``, ``partial``,
    ``failed``, ``no_data``) and, for a minimap2 check, the same under
    ``minimap2_*`` names.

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
    watched = tuple(sorted(
        c for c in (_candidate_taxids(entry, taxids_are_ncbi)
                    for entry in watchlist) if c))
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


def _candidate_taxids(entry: Dict[str, Any],
                      taxids_are_ncbi: bool) -> Tuple[int, ...]:
    """The report taxids a watched entry can stand under: its database taxid,
    then its NCBI taxid where the database's taxids are NCBI's. On any other
    database that number may be another organism's node (*B. anthracis* is
    4005020 on a grafted database and 1392 at NCBI). A synthetic number is
    no report's taxid."""
    numbers = [entry.get("db_taxid")]
    if taxids_are_ncbi:
        numbers.append(entry.get("taxid"))
    return tuple(dict.fromkeys(
        int(n) for n in numbers if is_real_ncbi_taxid(n)))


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
                       ) -> Dict[int, Tuple[str, Dict[str, Any]]]:
    """{taxid: (sample, result)} of the aggregate the pipeline wrote; for all
    samples (None) the sample with the most reads of the organism checked."""
    found: Dict[int, Tuple[str, Dict[str, Any]]] = {}
    for folder in ("validation", "blast_validation"):
        path = os.path.join(main_dir, folder, "validation_results.json")
        try:
            with open(path, "r") as f:
                data = json.load(f)
            for sample_id, by_taxid in data.get("results", {}).items():
                if sample not in (None, sample_id):
                    continue
                for number, entry in by_taxid.items():
                    taxid, result = int(number), _aggregate_result(entry)
                    held = found.get(taxid)
                    if held is None or (result["total_reads"]
                                        > held[1]["total_reads"]):
                        found[taxid] = (sample_id, result)
            break
        except OSError:
            continue  # not written, or removed meanwhile
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            logging.warning("Unexpected content in the validation results "
                            "%s: %s", path, e)
    return found


def _validated_reads(paths: List[str]) -> int:
    """The distinct reads with a hit in the BLAST files ``paths``."""
    reads = set()
    for path in paths:
        try:
            with open(path, "r") as f:
                reads.update(line.strip().split("\t", 1)[0]
                             for line in f if line.strip())
        except OSError:
            continue  # File was deleted or inaccessible
        except UnicodeDecodeError as e:
            logging.warning("BLAST file is not valid text %s: %s", path, e)
    return len(reads)


def _blast_file_result(paths: List[str], total_reads: int) -> Dict[str, Any]:
    """A BLAST result from its hit files alone. The rate is clamped: a read
    set extracted from a superset of the denominator (an older report, a
    wider clade) must never read as more than fully validated."""
    validated = _validated_reads(paths)
    rate = (min(validated / total_reads * 100, 100.0) if total_reads > 0
            else 0.0)
    return {"total_reads": total_reads, "validated_reads": validated,
            "validation_rate": round(rate, 1),
            "status": validation_level(rate, True)}


def _minimap2_stats(files: List[Tuple[str, str]], sample: Optional[str]
                    ) -> Optional[Dict[str, Any]]:
    """The stats file of ``sample``'s check, or of the check of most reads
    when no sample is given; None when there is none that can be read."""
    best = None
    for path in (path for name, path in files if sample in (None, name)):
        try:
            with open(path, "r") as f:
                stats = json.load(f)
            if best is None or (_number(stats, "total_reads")
                                > _number(best, "total_reads")):
                best = stats
        except (OSError, ValueError, TypeError, AttributeError) as e:
            logging.warning("Unreadable minimap2 stats %s: %s", path, e)
    return best


def _load_blast_validation_data_uncached(
    main_dir: str,
    watched: Tuple[Tuple[int, ...], ...],
    sample: Optional[str] = None
) -> Dict[int, Dict[str, Any]]:
    """``load_blast_validation_data``, read from the pipeline's files.

    ``watched`` holds the report taxids of each watched entry. The aggregate
    and the per-pair files SUPPLEMENT each other per taxid and method: the
    aggregate holds only the method of the last validation, so a check with
    BLAST alone leaves the run's minimap2 result in its own file, and the
    other way round. Returning the first non-empty source whole hid genuine
    results (audit 2026-08-16, finding L14; live test 2026-11-24).
    """
    # Import here to avoid circular imports
    from nanometa_live.core.utils.classification_loaders import load_kraken_data

    one = None if sample in (None, "All Samples") else sample
    chosen = _aggregate_results(main_dir, one)
    results = {taxid: result for taxid, (_, result) in chosen.items()}

    # nanometanf publishes to validation/blast/; the others are legacy names.
    blast_dir = next(
        (folder for folder in (
            os.path.join(main_dir, "validation", "blast"),
            os.path.join(main_dir, "blast_validation"),
            os.path.join(main_dir, "blast")) if os.path.exists(folder)), None)
    if blast_dir is not None:
        # An entry without a BLAST measurement (status no_data: a minimap2
        # check) must not hide the hit files on disk.
        unread = {taxid: [path for _, path in files] for taxid, files
                  in _pair_files(blast_dir, "blast", one).items()
                  if results.get(taxid, {}).get("status", "no_data") == "no_data"}
        frame = load_kraken_data(main_dir, sample) if unread else None
        for taxid, paths in unread.items():
            row = (frame[frame["taxid"] == taxid] if frame is not None
                   and not frame.empty else None)
            total = (_clade_reads(row.iloc[0])
                     if row is not None and not row.empty else 0)
            results[taxid] = {**results.get(taxid, {}),
                              **_blast_file_result(paths, total)}

    for taxid, files in _pair_files(
            os.path.join(main_dir, "validation", "minimap2"), "minimap2",
            one).items():
        result = results.get(taxid)
        if result is not None and "minimap2_validated_reads" in result:
            continue
        stats = _minimap2_stats(
            files, chosen[taxid][0] if taxid in chosen else one)
        if stats is None:
            continue
        total = int(_number(stats, "total_reads"))
        if result is None:
            result = results[taxid] = {
                "total_reads": total, "validated_reads": 0,
                "validation_rate": 0.0, "status": "no_data"}
        # Its share is of the reads this check was given, not of BLAST's.
        result.update(_minimap2_fields(stats), minimap2_total_reads=total)

    if blast_dir is not None:
        for taxids in watched:
            if not any(taxid in results for taxid in taxids):
                results.update((taxid, {
                    "total_reads": 0, "validated_reads": 0,
                    "validation_rate": 0.0, "status": "no_data"})
                    for taxid in taxids)
    return results
