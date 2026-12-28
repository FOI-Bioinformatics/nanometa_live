"""Results trees for the Quality Control routes' tests and API fixtures.

The file formats are those the QC loaders read: a flat Kraken2 report per
sample, fastp JSON, SeqKit TSV, chopper's counts files, real-time batch
snapshots and the canonical manifest. Every file is dated past the loaders'
stability window (``backdate``); ``at`` gives every file one fixed time, so
that a fixture built from the tree does not depend on when it was built.
"""

import json
import os
import time
from typing import Iterable, List, Optional, Sequence

#: Seconds a file is dated back by default: past the 1 s stability window.
SETTLED_AGE_S = 30


def backdate(root, at: Optional[float] = None) -> None:
    """Date every file and folder under ``root`` (and root) at ``at``, by
    default ``SETTLED_AGE_S`` ago."""
    then = time.time() - SETTLED_AGE_S if at is None else at
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (then, then))
        os.utime(dirpath, (then, then))


def _write(path, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def write_kreport(root, sample: str, classified: int, unclassified: int,
                  species: int = 1) -> None:
    """A flat report: unclassified, root and ``species`` species rows that
    share the classified reads."""
    total = classified + unclassified
    share = (lambda n: n * 100 / total) if total else (lambda n: 0.0)
    lines = [f"{share(unclassified):.2f}\t{unclassified}\t{unclassified}\tU"
             f"\t0\tunclassified",
             f"{share(classified):.2f}\t{classified}\t0\tR\t1\troot"]
    left = classified
    for i in range(species):
        reads = left if i == species - 1 else classified // species
        left -= reads
        lines.append(f"{share(reads):.2f}\t{reads}\t{reads}\tS"
                     f"\t{1_000_000 + i}\t  Species {i:04d}")
    _write(os.path.join(root, "kraken2", f"{sample}.kraken2.report.txt"),
           "\n".join(lines) + "\n")


def write_fastp(root, sample: str, *, before: int, after: int, low_q: int,
                short: int, many_n: int, q20: float = 0.85, q30: float = 0.65,
                bases_per_read: int = 1300, positions: int = 60) -> None:
    bases = after * bases_per_read
    payload = {
        "summary": {
            "before_filtering": {"total_reads": before,
                                 "total_bases": before * (bases_per_read + 100)},
            "after_filtering": {"total_reads": after, "total_bases": bases,
                                "q20_bases": int(bases * q20),
                                "q30_bases": int(bases * q30),
                                "gc_content": 0.47}},
        "filtering_result": {"passed_filter_reads": after,
                             "low_quality_reads": low_q,
                             "too_short_reads": short,
                             "too_many_N_reads": many_n},
        "read1_after_filtering": {"quality_curves": {
            "mean": [20.0 + (i % 7) for i in range(positions)]}},
    }
    _write(os.path.join(root, "fastp", f"{sample}.fastp.json"),
           json.dumps(payload))


_SEQKIT_HEADER = ("file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\t"
                  "max_len\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\tN50\n")


def write_seqkit(root, sample: str, reads: int, mean_len: int = 1000,
                 q20: float = 80.0, q30: float = 60.0) -> None:
    _write(os.path.join(root, "seqkit", f"{sample}.tsv"),
           _SEQKIT_HEADER
           + f"{sample}.chopped.fastq.gz\tFASTQ\tDNA\t{reads}\t"
             f"{reads * mean_len}\t{max(mean_len // 5, 50)}\t"
             f"{float(mean_len)}\t{mean_len * 9}\t{q20}\t{q30}\t15.0\t49.0"
             f"\t{mean_len + mean_len // 2}\n")


def write_chopper(root, sample: str, kept: int, total: int,
                  batch: int = 1) -> None:
    _write(os.path.join(root, "chopper", sample, "counts",
                        f"{sample}.{batch}.chopper_counts.txt"),
           f"Kept {kept} reads out of {total} reads\n")


def write_batch_stats(root, batch: int, *, files: int,
                      estimated_reads: int) -> None:
    _write(os.path.join(root, "realtime_batch_stats",
                        f"batch_{batch}_snapshot.json"),
           json.dumps({"batch_info": {"batch_id": batch},
                       "file_statistics": {
                           "file_count": files,
                           "estimated_total_reads": estimated_reads}}))


def write_manifest(root, samples: Sequence[str],
                   failed: Iterable[str] = ()) -> None:
    _write(os.path.join(root, "canonical", "_manifest.json"),
           json.dumps({"samples": list(samples),
                       "failed_samples": list(failed)}))


# --------------------------------------------------------------------------- #
# Named trees
# --------------------------------------------------------------------------- #

def tree_fastp(root) -> None:
    """Two barcodes filtered by fastp; Kraken2 counted fewer reads than
    fastp kept."""
    write_fastp(root, "barcode01", before=1000, after=800, low_q=120,
                short=60, many_n=20)
    write_fastp(root, "barcode02", before=2000, after=1000, low_q=700,
                short=250, many_n=50, q20=0.55, q30=0.3)
    write_kreport(root, "barcode01", 600, 100)
    write_kreport(root, "barcode02", 300, 600)


def tree_chopper(root) -> None:
    """chopper's counts, SeqKit's statistics and Kraken2 reports; Kraken2
    lags SeqKit for barcode01 (a read-set mismatch), and two batch
    snapshots count five files."""
    write_chopper(root, "barcode01", 120, 150)
    write_chopper(root, "barcode02", 900, 1000)
    write_seqkit(root, "barcode01", 120)
    write_seqkit(root, "barcode02", 900)
    write_kreport(root, "barcode01", 80, 20)
    write_kreport(root, "barcode02", 500, 400)
    write_batch_stats(root, 1, files=3, estimated_reads=999)
    write_batch_stats(root, 2, files=2, estimated_reads=888)


def tree_seqkit_only(root) -> None:
    """SeqKit's statistics and no Kraken2 report (the first minute of a
    real-time run)."""
    write_seqkit(root, "barcode01", 400)
    write_seqkit(root, "barcode02", 1500, mean_len=800)


def tree_kraken_only(root) -> None:
    write_kreport(root, "barcode01", 30, 170)
    write_kreport(root, "barcode02", 900, 100)


def tree_amplicon(root) -> None:
    """Short reads (amplicon length 300 bp) behind chopper."""
    for i, sample in enumerate(("barcode01", "barcode02")):
        write_chopper(root, sample, 900 + 100 * i, 1000 + 100 * i)
        write_seqkit(root, sample, 900 + 100 * i, mean_len=300, q20=55.0,
                     q30=30.0)
        write_kreport(root, sample, 300 + 200 * i, 600 - 100 * i)


def tree_every_status(root) -> None:
    """One sample per table status: complete (90%), review (60%), issue
    (20%), no data (SeqKit statistics and no Kraken2 report)."""
    for sample, classified, unclassified in (("barcode01", 900, 100),
                                             ("barcode02", 600, 400),
                                             ("barcode03", 200, 800)):
        write_seqkit(root, sample, classified + unclassified)
        write_kreport(root, sample, classified, unclassified)
    write_seqkit(root, "barcode04", 700)


TREES = {"fastp": tree_fastp, "chopper": tree_chopper,
         "seqkit_only": tree_seqkit_only, "kraken_only": tree_kraken_only,
         "amplicon": tree_amplicon, "every_status": tree_every_status}


def build_tree(root, name: str, at: Optional[float] = None) -> str:
    """Write the named tree under ``root``, date it, return its path."""
    os.makedirs(root, exist_ok=True)
    TREES[name](str(root))
    backdate(str(root), at)
    return str(root)


def scale_names(n: int = 96, name_length: Optional[int] = None) -> List[str]:
    """``barcode01`` .. ``barcodeNN`` (9 characters); with ``name_length``,
    names of that many characters ending in the number."""
    if name_length is None:
        return [f"barcode{j:02d}" for j in range(1, n + 1)]
    return [f"{'s' * (name_length - 3)}{j:03d}" for j in range(1, n + 1)]


def tree_96(root, layout: str = "seqkit_chopper", *,
            names: Optional[Sequence[str]] = None, species: int = 129,
            batches: int = 0, at: Optional[float] = None) -> str:
    """96 samples, each with a Kraken2 report of ``species`` species and the
    QC output of ``layout``: "seqkit_chopper" (SeqKit statistics and
    chopper's counts, as the browser tests' dataset) or "fastp" (a fastp
    report with a 300-position quality curve). ``batches`` real-time batch
    snapshots are written beside them."""
    names = list(names or scale_names())
    for j, sample in enumerate(names, start=1):
        kept = 4000 + 37 * j
        classified = int(kept * (0.35 + (j % 13) / 20))
        write_kreport(root, sample, classified, kept - classified, species)
        if layout == "fastp":
            write_fastp(root, sample, before=kept + 400 + j, after=kept,
                        low_q=300, short=90 + j, many_n=10, positions=300)
        else:
            write_seqkit(root, sample, kept, mean_len=900 + 7 * j)
            write_chopper(root, sample, kept, kept + 400 + j)
    for b in range(1, batches + 1):
        write_batch_stats(root, b, files=1, estimated_reads=4000)
    backdate(str(root), at)
    return str(root)
