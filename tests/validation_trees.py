"""Results trees for the Validation view and its oracle.

Each writer builds one results folder under ``results`` and back-dates every
file by two minutes, so the parser's and the loaders' stability windows have
passed. ``TREES`` names the trees the oracle of Dash's Validation tab was
recorded over (``tests/fixtures/validation_oracle/record_oracle.py``).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from tests.validation.generate_synthetic_data import (
    _blast_tsv_lines,
    _generate_amplicon_paf_lines,
    _minimap2_stats_dict,
    generate_all_synthetic_data,
)


def _backdate(root: Path, seconds: float = 120.0) -> None:
    t = time.time() - seconds
    for folder, _dirs, files in os.walk(str(root)):
        for name in files:
            os.utime(os.path.join(folder, name), (t, t))


def _dirs(results: Path):
    vdir = Path(results) / "validation"
    blast, mm2 = vdir / "blast", vdir / "minimap2"
    blast.mkdir(parents=True, exist_ok=True)
    mm2.mkdir(parents=True, exist_ok=True)
    return vdir, blast, mm2


def _tsv(path: Path, n_reads: int, identity: float, seed: int) -> None:
    path.write_text("\n".join(_blast_tsv_lines(n_reads, identity, seed=seed)) + "\n")


def _stats(path: Path, *args) -> None:
    path.write_text(json.dumps(_minimap2_stats_dict(*args)))


def write_synthetic(results) -> None:
    """The five-barcode synthetic tree (``generate_all_synthetic_data``)."""
    results = Path(results)
    generate_all_synthetic_data(results)
    _backdate(results)


def write_minimap2_only(results) -> None:
    """Coverage results only: two minimap2 statistics files, no BLAST file
    and no aggregate (a run with ``validation_method: minimap2``)."""
    _vdir, _blast, mm2 = _dirs(results)
    _stats(mm2 / "barcode01_taxid1639.minimap2_stats.json", "barcode01", 1639,
           "Listeria monocytogenes", 4200, 4000, 96.0, 0.88, 58.0)
    _stats(mm2 / "barcode02_taxid263.minimap2_stats.json", "barcode02", 263,
           "Francisella tularensis", 3800, 3650, 97.8, 0.94, 56.0)
    _backdate(Path(results))


def write_minimap2_aggregate_beside_blast(results) -> None:
    """A minimap2-only aggregate (taxid 1280) beside an on-disk BLAST TSV for
    taxid 562 that the aggregate omits (the TestAggregateWinsHidesBlast
    shape, tests/test_blast_validation_parser.py)."""
    vdir, blast, _mm2 = _dirs(results)
    (vdir / "validation_results.json").write_text(json.dumps({
        "timestamp": "2026-11-30T00:00:00", "validation_method": "minimap2",
        "results": {"barcode01": {"1280": {
            "species": "Staphylococcus aureus", "validation_method": "minimap2",
            "kraken_reads": 500, "mapped_reads": 480, "hit_rate": 0.96,
            "avg_mapq": 55.0, "ref_name": "NC_007795.1", "ref_length": 2821361,
        }}},
    }))
    _tsv(blast / "barcode01_taxid562.blast.tsv", 40, 98.0, seed=562)
    _backdate(Path(results))


#: A BLAST TSV that pandas reads with 12 columns but whose identity column is
#: text: ``parse_blast_tabular`` raises on the mean and records the error, so
#: the result is Failed (the check itself did not complete).
FAILED_TSV = "".join(
    "\t".join([f"read_{i}", "ref_contig", "not-a-number", "500", "1", "0",
               "1", "500", "1", "500", "1e-50", "900"]) + "\n"
    for i in range(5))


def write_failed_tsv(results) -> None:
    """barcode01/562: a BLAST TSV that fails to parse (Failed); its minimap2
    statistics name the organism and give the read total. barcode01/1280: a
    sound BLAST TSV (25 reads of 30 at 97%)."""
    _vdir, blast, mm2 = _dirs(results)
    (blast / "barcode01_taxid562.blast.tsv").write_text(FAILED_TSV)
    _stats(mm2 / "barcode01_taxid562.minimap2_stats.json", "barcode01", 562,
           "Escherichia coli", 300, 250, 97.0, 0.80, 50.0)
    _tsv(blast / "barcode01_taxid1280.blast.tsv", 25, 97.0, seed=1280)
    _stats(mm2 / "barcode01_taxid1280.minimap2_stats.json", "barcode01", 1280,
           "Staphylococcus aureus", 30, 28, 97.0, 0.80, 50.0)
    _backdate(Path(results))


def write_on_demand_supersedes(results) -> None:
    """The pipeline's aggregate holds barcode01/1280 as a BLAST check of 10
    reads in 100 (Low Confidence) and barcode02/562 (Confirmed); an on-demand
    re-check of barcode01/1280 found 90 of 100 at 98% (Confirmed) and must
    replace the pipeline's result in place."""
    vdir, _blast, _mm2 = _dirs(results)
    (vdir / "validation_results.json").write_text(json.dumps({
        "timestamp": "2026-11-30T00:00:00", "validation_method": "blast",
        "results": {
            "barcode01": {"1280": {
                "species": "Staphylococcus aureus", "validation_method": "blast",
                "kraken_reads": 100, "blast_hits": 10, "hit_rate": 0.10,
                "avg_identity": 95.0, "avg_coverage": 0.5}},
            "barcode02": {"562": {
                "species": "Escherichia coli", "validation_method": "blast",
                "kraken_reads": 200, "blast_hits": 190, "hit_rate": 0.95,
                "avg_identity": 99.0, "avg_coverage": 0.9}},
        },
    }))
    od = Path(results) / "on_demand_validation"
    od.mkdir(parents=True, exist_ok=True)
    (od / "barcode01_1280_validation.json").write_text(json.dumps({
        "sample_id": "barcode01", "taxid": 1280, "species": "Staphylococcus aureus",
        "validation_method": "blast", "total_reads": 100, "validated_reads": 90,
        "percent_validated": 90.0, "percent_identity_mean": 98.0,
    }))
    _backdate(Path(results))


#: The database node of *B. anthracis* on a flextaxd/GTDB build
#: (``Bacillus_A anthracis``), and the NCBI taxid of the same organism, which
#: on that database is the node of another organism.
GTDB_ANTHRACIS = 4005020
NCBI_ANTHRACIS = 1392
GTDB_ENTRIES = [{
    "name": "Bacillus anthracis", "taxid": NCBI_ANTHRACIS, "db_taxid": GTDB_ANTHRACIS,
    "threat_level": "critical", "enabled": True,
}]


def _blast_stats(path: Path, sample: str, taxid: int, total: int) -> None:
    path.write_text(json.dumps({"sample_id": sample, "taxid": taxid,
                                "total_reads": total}))


def write_gtdb(results) -> None:
    """BLAST results keyed by database taxids and carrying no species name:
    barcode01/4005020 (*B. anthracis*'s database node, 30 of 32 reads at 99%)
    and barcode01/1392 (on this database another organism's node, 12 of 40
    reads at 96%). The read totals come from the BLAST statistics files."""
    _vdir, blast, _mm2 = _dirs(results)
    _tsv(blast / f"barcode01_taxid{GTDB_ANTHRACIS}.blast.tsv", 30, 99.0, seed=5)
    _blast_stats(blast / f"barcode01_taxid{GTDB_ANTHRACIS}.blast_stats.json",
                 "barcode01", GTDB_ANTHRACIS, 32)
    _tsv(blast / f"barcode01_taxid{NCBI_ANTHRACIS}.blast.tsv", 12, 96.0, seed=6)
    _blast_stats(blast / f"barcode01_taxid{NCBI_ANTHRACIS}.blast_stats.json",
                 "barcode01", NCBI_ANTHRACIS, 40)
    _backdate(Path(results))


#: name -> (writer, samples recorded besides All Samples, validation_method)
TREES = {
    "synthetic": (write_synthetic,
                  ("barcode01", "barcode02", "barcode03", "barcode04", "barcode05"),
                  "both"),
    "minimap2_only": (write_minimap2_only, (), "minimap2"),
    "minimap2_aggregate_beside_blast": (write_minimap2_aggregate_beside_blast, (), "both"),
    "failed_tsv": (write_failed_tsv, (), "both"),
    "on_demand": (write_on_demand_supersedes, (), "blast"),
}


def write_both_aggregate(results) -> None:
    """An aggregate whose "both" entries the parser expands (plan 3f, V13 to
    V15).

    barcode01/1773: a "both" entry with minimap2 fields, read as a BLAST-class
    result (3,200 of 3,500, Confirmed) and a separate minimap2 record (700 of
    3,500, Low Confidence) of the same check. barcode01/1280: a "both" entry
    without minimap2 fields, the pair's only coverage-class result.
    barcode02/1639: minimap2, query coverage 0.95, no PAF (genome breadth not
    measured). barcode02/263: minimap2, query coverage 0.5, an amplicon PAF
    (genome breadth measured, concentrated). barcode03/1280: a "both" entry
    with neither minimap2 fields nor a MAPQ (its mapping quality was not
    measured)."""
    vdir, _blast, mm2 = _dirs(results)
    (vdir / "validation_results.json").write_text(json.dumps({
        "timestamp": "2026-11-30T00:00:00", "validation_method": "both",
        "results": {
            "barcode01": {
                "1773": {
                    "species": "Mycobacterium tuberculosis", "validation_method": "both",
                    "kraken_reads": 3500, "blast_hits": 3200, "hit_rate": 0.914,
                    "avg_identity": 97.5, "avg_coverage": 0.90,
                    "minimap2_mapped": 700, "minimap2_hit_rate": 0.2,
                    "minimap2_identity": 96.0, "avg_mapq": 40.0,
                    "ref_name": "NC_000962.3", "ref_length": 4411532},
                "1280": {
                    "species": "Staphylococcus aureus", "validation_method": "both",
                    "kraken_reads": 300, "blast_hits": 280, "hit_rate": 0.933,
                    "avg_identity": 98.0, "avg_coverage": 0.70, "avg_mapq": 50.0,
                    "ref_name": "NC_007795.1", "ref_length": 2821361},
            },
            "barcode02": {
                "1639": {
                    "species": "Listeria monocytogenes", "validation_method": "minimap2",
                    "kraken_reads": 400, "mapped_reads": 380, "hit_rate": 0.95,
                    "avg_identity": 96.0, "avg_coverage": 0.95, "avg_mapq": 58.0},
                "263": {
                    "species": "Francisella tularensis", "validation_method": "minimap2",
                    "kraken_reads": 400, "mapped_reads": 390, "hit_rate": 0.975,
                    "avg_identity": 97.8, "avg_coverage": 0.50, "avg_mapq": 55.0},
            },
            "barcode03": {
                "1280": {
                    "species": "Staphylococcus aureus", "validation_method": "both",
                    "kraken_reads": 200, "blast_hits": 190, "hit_rate": 0.95,
                    "avg_identity": 98.0, "avg_coverage": 0.60},
            },
        },
    }))
    lines = _generate_amplicon_paf_lines("Francisella_tularensis_chr", 1892775,
                                         435, 428, 200, seed=263)
    (mm2 / "barcode02_taxid263.paf").write_text("\n".join(lines) + "\n")
    _backdate(Path(results))


def write_gtdb_coverage(results) -> None:
    """Coverage results keyed by database taxids and carrying no species
    name: barcode01/4005020 (*B. anthracis*'s database node) and
    barcode01/1392 (on this database another organism's node)."""
    _vdir, _blast, mm2 = _dirs(results)
    for taxid in (GTDB_ANTHRACIS, NCBI_ANTHRACIS):
        _stats(mm2 / f"barcode01_taxid{taxid}.minimap2_stats.json", "barcode01",
               taxid, "", 300, 280, 97.0, 0.80, 50.0)
    _backdate(Path(results))


#: The trees of the coverage oracle (plan 3f,
#: ``tests/fixtures/validation_coverage_oracle/record_oracle.py``): plan 3e's,
#: the expanded "both" aggregate and the BLAST-only GTDB tree.
COVERAGE_TREES = {
    **TREES,
    "both_aggregate": (write_both_aggregate, ("barcode01", "barcode02", "barcode03"),
                       "both"),
    "gtdb": (write_gtdb, (), "both"),
}


#: The validation tree of plan 3e's working budgets (ruling P3): 129 watched
#: organisms by 24 samples, every pair with a BLAST and a minimap2 result
#: and two batches, built by ``scripts/perf/fixtures.py``.
SCALE_SAMPLES = 24
SCALE_ORGANISMS = 129
#: Reads in the BLAST file of barcode01's first organism in the scale tree.
SCALE_READS = 50_000


def scale_spec():
    from scripts.perf.fixtures import FixtureSpec
    return FixtureSpec(n_samples=SCALE_SAMPLES,
                       validation_pairs=SCALE_ORGANISMS * SCALE_SAMPLES,
                       validation_batches=2)


def scale_entries() -> list:
    """The 129 watched organisms, named by the tree's database taxids."""
    from scripts.perf.fixtures import _TAXID_VALIDATION_BASE
    return [{"name": f"Organism {i:03d}", "taxid": 9_000_000 + i,
             "db_taxid": _TAXID_VALIDATION_BASE + i, "threat_level": "high",
             "enabled": True} for i in range(SCALE_ORGANISMS)]


def scale_reads_taxid() -> int:
    """The taxid of barcode01's result whose BLAST file holds
    ``SCALE_READS`` reads."""
    from scripts.perf.fixtures import _TAXID_VALIDATION_BASE
    return _TAXID_VALIDATION_BASE


def scale_tree(base) -> str:
    """The scale tree under ``base``; barcode01's first organism's BLAST
    file is replaced by one of ``SCALE_READS`` reads. Returns the folder."""
    from scripts.perf.fixtures import build_fixture
    root = build_fixture(scale_spec(), Path(base))
    tsv = (root / "validation" / "blast"
           / f"barcode01_taxid{scale_reads_taxid()}.blast.tsv")
    lines = _blast_tsv_lines(SCALE_READS, 98.0, seed=7)
    tsv.write_text("\n".join(lines) + "\n")
    _backdate(root)
    return str(root)


def config_for(results, method: str = "both", **extra) -> dict:
    """The configuration the oracle and the view tests use for ``results``."""
    config = {"blast_validation": True, "results_output_directory": str(results),
              "validation_method": method}
    config.update(extra)
    return config


# --------------------------------------------------------------------------- #
# PAF files of the coverage detail (plan 3f Task 3)
# --------------------------------------------------------------------------- #

def _paf_line(name: str, ref: str, ref_len: int, start: int, end: int, mapq: int) -> str:
    qlen = end - start
    return "\t".join([name, str(qlen), "0", str(qlen), "+", ref, str(ref_len),
                      str(start), str(end), str(int(qlen * 0.95)), str(qlen), str(mapq)])


def multicontig_paf_lines(n_contigs: int = 5, contig_len: int = 60_000,
                          reads_per_contig: int = 40, seed: int = 1280):
    """Reads over ``n_contigs`` contigs of one draft assembly, MAPQ 0 to 60."""
    import random
    rng = random.Random(seed)
    lines = []
    for c in range(n_contigs):
        ref = f"contig_{c:03d}"
        for i in range(reads_per_contig):
            length = rng.randint(500, 4000)
            start = rng.randint(0, contig_len - length)
            lines.append(_paf_line(f"r{c}_{i}", ref, contig_len, start, start + length,
                                   rng.choice([0, 20, 40, 60])))
    return lines


def small_reference_paf_lines(ref_len: int = 30_000, n_reads: int = 100, seed: int = 562):
    """Reads over a 30 kbp reference (Dash smooths it over ref_len // 1000)."""
    import random
    rng = random.Random(seed)
    lines = []
    for i in range(n_reads):
        length = rng.randint(300, 3000)
        start = rng.randint(0, ref_len - length)
        lines.append(_paf_line(f"s{i}", "small_ref", ref_len, start, start + length,
                               rng.choice([10, 30, 60])))
    return lines


def multicopy_amplicon_paf_lines(ref_len: int = 2_000_000, seed: int = 1639):
    """A 16S-like gene at two loci 1.4 Mbp apart, about 15x each: concentrated
    coverage that is not one locus (Dash does not zoom)."""
    import random
    rng = random.Random(seed)
    lines = []
    for locus in (100_000, 1_500_000):
        for i in range(30):
            start = locus + rng.randint(0, 50)
            end = locus + 500 - rng.randint(0, 50)
            lines.append(_paf_line(f"m{locus}_{i}", "multicopy_chr", ref_len, start, end, 60))
    return lines


def low_mapq_paf_lines():
    """Alignments whose MAPQ is 5 at most: every one is below a filter of 10."""
    return [_paf_line(f"q{i}", "low_ref", 50_000, i * 400, i * 400 + 2000, i % 6)
            for i in range(100)]


def write_coverage_pafs(results) -> None:
    """The synthetic tree plus PAFs of other shapes: barcode03/1280 a
    five-contig draft assembly, barcode04/562 a 30 kbp reference,
    barcode02/1639 a two-copy amplicon, barcode05/562 alignments of MAPQ 5 at
    most, and barcode04/1280 an on-demand PAF only (a three-contig assembly).
    Every file back-dated."""
    write_synthetic(results)
    mm2 = Path(results) / "validation" / "minimap2"
    for name, lines in (("barcode03_taxid1280.paf", multicontig_paf_lines()),
                        ("barcode04_taxid562.paf", small_reference_paf_lines()),
                        ("barcode02_taxid1639.paf", multicopy_amplicon_paf_lines()),
                        ("barcode05_taxid562.paf", low_mapq_paf_lines())):
        (mm2 / name).write_text("\n".join(lines) + "\n")
    od = Path(results) / "on_demand_validation"
    od.mkdir(parents=True, exist_ok=True)
    (od / "barcode04_1280_ondemand.paf").write_text(
        "\n".join(multicontig_paf_lines(n_contigs=3, seed=4)) + "\n")
    _backdate(Path(results))


# --------------------------------------------------------------------------- #
# Consensus results (plan 3f Task 4)
# --------------------------------------------------------------------------- #

def _consensus(cdir: Path, sample: str, taxid: int, species: str, *, start: int,
               end: int, n_count: int, mean_depth: float = 40.0, ref_name: str = "ref_contig",
               fasta: bool = True) -> None:
    """One ``*.consensus_stats.json`` (and its FASTA when ``fasta``); ``end``
    below ``start`` writes a result without a consensus (span 0)."""
    from tests.validation.generate_synthetic_data import _consensus_fasta
    span = max(0, end - start + 1)
    stem = f"{sample}_taxid{taxid}"
    (cdir / f"{stem}.consensus_stats.json").write_text(json.dumps({
        "sample_id": sample, "taxid": taxid, "species": species,
        "validation_method": "consensus", "ref_name": ref_name, "ref_length": 2_000_000,
        "covered_start": start if span else 0, "covered_end": end if span else 0,
        "span": span, "mean_depth": mean_depth if span else 0.0,
        "min_depth_threshold": 10, "n_count": n_count, "consensus_length": span,
        "total_reads": 900, "mapped_reads": 850 if span else 3}))
    if fasta and span:
        (cdir / f"{stem}.consensus.fasta").write_text(
            _consensus_fasta(sample, taxid, ref_name, start, end, n_count, seed=taxid))


def write_consensus_cases(results) -> None:
    """The synthetic tree (barcode05/263 and barcode01/1773 with a
    consensus) plus: barcode02/1639, 400 of 2,001 positions masked (20%);
    barcode03/562, no consensus (span 0, no FASTA); barcode04/4005020 and
    barcode04/1392, statistics without a species name (a GTDB database's
    nodes); barcode02/263, statistics whose FASTA is missing."""
    write_synthetic(results)
    cdir = Path(results) / "validation" / "consensus"
    _consensus(cdir, "barcode02", 1639, "Listeria monocytogenes", start=1000, end=3000,
               n_count=400)
    _consensus(cdir, "barcode03", 562, "Escherichia coli", start=1, end=0, n_count=0)
    _consensus(cdir, "barcode04", GTDB_ANTHRACIS, "", start=500, end=1700, n_count=12)
    _consensus(cdir, "barcode04", NCBI_ANTHRACIS, "", start=200, end=900, n_count=0)
    _consensus(cdir, "barcode02", 263, "Francisella tularensis", start=435, end=863,
               n_count=40, fasta=False)
    _backdate(Path(results))


#: The trees of the consensus oracle
#: (``tests/fixtures/validation_consensus_oracle/record_oracle.py``):
#: name -> (writer, samples recorded besides All Samples).
CONSENSUS_TREES = {
    "consensus_cases": (write_consensus_cases,
                        ("barcode01", "barcode02", "barcode03", "barcode04", "barcode05")),
    "minimap2_only": (write_minimap2_only, ("barcode01",)),
}


def write_coverage_states(results) -> None:
    """``write_coverage_pafs`` and the results the coverage detail's states
    need: barcode05/562 (alignments of MAPQ 5 at most: filtered above 5),
    barcode04/1773 (no PAF) and barcode04/1639 (a PAF that is not text:
    error) as minimap2 results the Validation view lists."""
    write_coverage_pafs(results)
    mm2 = Path(results) / "validation" / "minimap2"
    for sample, taxid, species in (("barcode05", 562, "Escherichia coli"),
                                   ("barcode04", 1773, "Mycobacterium tuberculosis"),
                                   ("barcode04", 1639, "Listeria monocytogenes")):
        _stats(mm2 / f"{sample}_taxid{taxid}.minimap2_stats.json", sample, taxid,
               species, 300, 280, 97.0, 0.80, 50.0)
    (mm2 / "barcode04_taxid1639.paf").write_bytes(b"\xff\xfe\x00 not text\n" * 10)
    _backdate(Path(results))
