"""Staged results trees for the video recordings.

Each recipe writes the files a nanometanf run leaves in its output folder,
with fixed organisms and read counts, so a storyboard can count on a named
state: a detection that arrives in steps, an all-clear, a run too shallow
to call, a detection that also sits in a negative control, and a run with
confirmation results. Everything here is simulated and the videos say so.

Every write is back-dated: the loaders skip a file modified in the last
second, and a recording that reads one in that window shows an empty page.
"""
from __future__ import annotations

import gzip
import json
import os
import random
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import yaml

from scripts.video import RECIPE_NAMES, REPO_ROOT

#: Seconds a staged file is back-dated by, past the loaders' 1 s window.
BACKDATE_SECONDS = 5.0

_SEQKIT_COLUMNS = (
    "file", "format", "type", "num_seqs", "sum_len", "min_len", "avg_len",
    "max_len", "Q1", "Q2", "Q3", "sum_gap", "N50", "N50_num", "Q20(%)",
    "Q30(%)", "AvgQual", "GC(%)",
)


@dataclass(frozen=True)
class Organism:
    """A taxon and its lineage from domain down to its parent."""

    taxid: int
    name: str
    rank: str
    lineage: tuple[tuple[str, int, str], ...]


_BACTERIA = ("D", 2, "Bacteria")
_BACILLOTA = (_BACTERIA, ("P", 1239, "Bacillota"), ("C", 91061, "Bacilli"),
              ("O", 1385, "Bacillales"))
_GAMMA = (_BACTERIA, ("P", 1224, "Pseudomonadota"),
          ("C", 1236, "Gammaproteobacteria"))
_ACTINO = (_BACTERIA, ("P", 201174, "Actinomycetota"),
           ("C", 1760, "Actinomycetes"))
_FRANCISELLA = _GAMMA + (("O", 72273, "Thiotrichales"),
                         ("F", 34064, "Francisellaceae"),
                         ("G", 262, "Francisella"))

C_ACNES = Organism(1747, "Cutibacterium acnes", "S", _ACTINO + (
    ("O", 85009, "Propionibacteriales"), ("F", 31957, "Propionibacteriaceae"),
    ("G", 1912216, "Cutibacterium")))
M_LUTEUS = Organism(1270, "Micrococcus luteus", "S", _ACTINO + (
    ("O", 85006, "Micrococcales"), ("F", 1268, "Micrococcaceae"),
    ("G", 1269, "Micrococcus")))
B_SUBTILIS = Organism(1423, "Bacillus subtilis", "S", _BACILLOTA + (
    ("F", 186817, "Bacillaceae"), ("G", 1386, "Bacillus")))
S_EPIDERMIDIS = Organism(1282, "Staphylococcus epidermidis", "S", _BACILLOTA + (
    ("F", 90964, "Staphylococcaceae"), ("G", 1279, "Staphylococcus")))
P_FLUORESCENS = Organism(294, "Pseudomonas fluorescens", "S", _GAMMA + (
    ("O", 72274, "Pseudomonadales"), ("F", 135621, "Pseudomonadaceae"),
    ("G", 286, "Pseudomonas")))
A_JOHNSONII = Organism(40214, "Acinetobacter johnsonii", "S", _GAMMA + (
    ("O", 2887326, "Moraxellales"), ("F", 468, "Moraxellaceae"),
    ("G", 469, "Acinetobacter")))
S_PAUCIMOBILIS = Organism(13689, "Sphingomonas paucimobilis", "S", (
    _BACTERIA, ("P", 1224, "Pseudomonadota"), ("C", 28211, "Alphaproteobacteria"),
    ("O", 204457, "Sphingomonadales"), ("F", 41297, "Sphingomonadaceae"),
    ("G", 13687, "Sphingomonas")))
B_ANTHRACIS = Organism(1392, "Bacillus anthracis", "S", _BACILLOTA + (
    ("F", 186817, "Bacillaceae"), ("G", 1386, "Bacillus")))
F_TULARENSIS = Organism(263, "Francisella tularensis", "S", _FRANCISELLA)
F_T_HOLARCTICA = Organism(
    119857, "Francisella tularensis subsp. holarctica", "S1",
    _FRANCISELLA + (("S", 263, "Francisella tularensis"),))

#: Background flora and its share of classified reads.
BACKGROUND = (
    (C_ACNES, 0.27), (S_EPIDERMIDIS, 0.21), (P_FLUORESCENS, 0.17),
    (B_SUBTILIS, 0.13), (M_LUTEUS, 0.10), (S_PAUCIMOBILIS, 0.07),
    (A_JOHNSONII, 0.05),
)
FRANCISELLA_GENOME_BP = 1_892_775

Counts = dict[Organism, int]


def kraken_report(counts: Counts, unclassified: int) -> str:
    """A Kraken2 report for reads assigned directly to each organism."""
    nodes: dict[int, dict] = {1: {"rank": "R", "name": "root", "parent": None,
                                  "reads": 0, "cumul": 0}}
    for organism, reads in counts.items():
        parent = 1
        for rank, taxid, name in organism.lineage:
            nodes.setdefault(taxid, {"rank": rank, "name": name, "parent": parent,
                                     "reads": 0, "cumul": 0})
            parent = taxid
        node = nodes.setdefault(organism.taxid, {
            "rank": organism.rank, "name": organism.name, "parent": parent,
            "reads": 0, "cumul": 0})
        node["reads"] += reads
    for taxid, node in nodes.items():
        walk: Optional[int] = taxid
        while walk is not None:
            nodes[walk]["cumul"] += node["reads"]
            walk = nodes[walk]["parent"]
    total = unclassified + nodes[1]["cumul"]

    def line(cumul: int, reads: int, rank: str, taxid: int, name: str) -> str:
        share = 100 * cumul / total if total else 0.0
        return f"{share:6.2f}\t{cumul}\t{reads}\t{rank}\t{taxid}\t{name}"

    lines = [line(unclassified, unclassified, "U", 0, "unclassified")]

    def emit(taxid: int, depth: int) -> None:
        node = nodes[taxid]
        if node["cumul"] == 0:
            return
        lines.append(line(node["cumul"], node["reads"], node["rank"], taxid,
                          "  " * depth + node["name"]))
        children = [t for t, n in nodes.items() if n["parent"] == taxid]
        for child in sorted(children, key=lambda t: -nodes[t]["cumul"]):
            emit(child, depth + 1)

    emit(1, 0)
    return "\n".join(lines) + "\n"


def seqkit_tsv(sample: str, reads: int) -> str:
    rng = random.Random(f"seqkit/{sample}")
    avg_len = rng.randint(2400, 4200)
    row = {
        "file": f"{sample}.fastq.gz", "format": "FASTQ", "type": "DNA",
        "num_seqs": reads, "sum_len": reads * avg_len, "min_len": 1000,
        "avg_len": avg_len, "max_len": avg_len * 6, "Q1": int(avg_len * 0.6),
        "Q2": int(avg_len * 0.9), "Q3": int(avg_len * 1.4), "sum_gap": 0,
        "N50": int(avg_len * 1.3), "N50_num": reads // 3,
        "Q20(%)": round(rng.uniform(91, 96), 2),
        "Q30(%)": round(rng.uniform(72, 84), 2),
        "AvgQual": round(rng.uniform(14.5, 18.0), 2),
        "GC(%)": round(rng.uniform(44, 56), 2),
    }
    return ("\t".join(_SEQKIT_COLUMNS) + "\n"
            + "\t".join(str(row[c]) for c in _SEQKIT_COLUMNS) + "\n")


def background_counts(sample: str, classified: int) -> Counts:
    """Background flora for a sample, varied a little between samples."""
    rng = random.Random(f"background/{sample}")
    weights = [share * rng.uniform(0.7, 1.3) for _, share in BACKGROUND]
    scale = classified / sum(weights)
    return {org: int(w * scale) for (org, _), w in zip(BACKGROUND, weights)}


def write_sample(root: Path, sample: str, counts: Counts, unclassified: int) -> None:
    total = unclassified + sum(counts.values())
    _write(root / "kraken2" / f"{sample}.kraken2.report.txt",
           kraken_report(counts, unclassified))
    _write(root / "seqkit" / f"{sample}.tsv", seqkit_tsv(sample, total))


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _flora_sample(root: Path, sample: str, total: int, extra: Counts) -> None:
    unclassified = int(total * 0.22)
    counts = background_counts(sample, total - unclassified - sum(extra.values()))
    counts.update(extra)
    write_sample(root, sample, counts, unclassified)


# -- recipes ---------------------------------------------------------------

#: Share of the final read count present at each step of the detection run.
_DETECTION_GROWTH = (0.035, 0.25, 0.60, 1.0)
#: F. tularensis reads per step: (direct at species, at subsp. holarctica).
_DETECTION_HITS = {
    "barcode03": ((0, 0), (4, 8), (70, 170), (530, 1310)),
    "barcode05": ((0, 0), (0, 0), (0, 0), (90, 220)),
}


def _detection_run(root: Path, step: int) -> None:
    for number in range(1, 7):
        sample = f"barcode{number:02d}"
        final = random.Random(f"detection/{sample}").randint(52_000, 68_000)
        species, subspecies = _DETECTION_HITS.get(sample, ((0, 0),) * 4)[step]
        extra = {}
        if species or subspecies:
            extra = {F_TULARENSIS: species, F_T_HOLARCTICA: subspecies}
        _flora_sample(root, sample, int(final * _DETECTION_GROWTH[step]), extra)
    if step == 3:
        hits = {
            "barcode03": dict(total=1840, mapped=1795, blast_hits=1780, paf_reads=1795),
            "barcode05": dict(total=310, mapped=301, blast_hits=296, paf_reads=301),
        }
        for sample, numbers in hits.items():
            _confirmation_files(root, sample, **numbers)
        _write(root / "validation" / "validation_results.json",
               json.dumps(_confirmation_aggregate(hits), indent=2))


def _confirmation_aggregate(hits: dict[str, dict]) -> dict:
    """The run-end summary nanometanf writes: it carries the read totals
    the per-pair BLAST files lack, without which a match cannot be graded."""
    taxid = str(F_TULARENSIS.taxid)
    return {
        "pipeline_version": "simulated",
        "validation_method": "both",
        "timestamp": "2026-12-26T00:00:00",
        "results": {
            sample: {taxid: {
                "taxid": F_TULARENSIS.taxid,
                "species": F_TULARENSIS.name,
                "validation_method": "both",
                "kraken_reads": n["total"],
                "blast_hits": n["blast_hits"],
                "hit_rate": round(n["blast_hits"] / n["total"], 3),
                "avg_identity": 98.1,
                "avg_coverage": 0.93,
                "minimap2_mapped": n["mapped"],
                "minimap2_hit_rate": round(n["mapped"] / n["total"], 3),
                "minimap2_identity": 97.9,
                "avg_mapq": 57.0,
            }}
            for sample, n in hits.items()
        },
    }


def _confirmation_files(root: Path, sample: str, *, total: int, mapped: int,
                        blast_hits: int, paf_reads: int) -> None:
    from tests.validation import generate_synthetic_data as synthetic

    stem = f"{sample}_taxid{F_TULARENSIS.taxid}"
    seed = F_TULARENSIS.taxid + int(sample[-2:])
    _write(root / "validation" / "blast" / f"{stem}.blast.tsv",
           "\n".join(synthetic._blast_tsv_lines(blast_hits, 98.1, seed=seed)) + "\n")
    _write(root / "validation" / "minimap2" / f"{stem}.minimap2_stats.json",
           json.dumps(synthetic._minimap2_stats_dict(
               sample, F_TULARENSIS.taxid, F_TULARENSIS.name, total, mapped,
               97.9, 0.93, 57.0, ref_name="NZ_CP009694.1")))
    _write(root / "validation" / "minimap2" / f"{stem}.paf",
           "\n".join(synthetic._generate_paf_lines(
               "NZ_CP009694.1", FRANCISELLA_GENOME_BP, paf_reads, seed=seed)) + "\n")


def _all_clear(root: Path, step: int) -> None:
    for number in range(1, 7):
        sample = f"barcode{number:02d}"
        total = random.Random(f"clear/{sample}").randint(46_000, 55_000)
        _flora_sample(root, sample, total, {})


def _too_shallow(root: Path, step: int) -> None:
    write_sample(root, "barcode01", {C_ACNES: 3}, 1)
    write_sample(root, "barcode02", {B_SUBTILIS: 1}, 1)


def _negative_control(root: Path, step: int) -> None:
    _flora_sample(root, "barcode01", 51_300, {})
    _flora_sample(root, "barcode02", 48_900, {B_ANTHRACIS: 2100})
    _flora_sample(root, "barcode03", 53_700, {})
    _flora_sample(root, "NTC", 240, {B_ANTHRACIS: 6})


def _confirmation(root: Path, step: int) -> None:
    from tests.validation import generate_synthetic_data as synthetic

    synthetic.generate_all_synthetic_data(root)


def _before_first_run(root: Path, step: int) -> None:
    """A sequencing folder and a database folder, and nothing analysed.

    The database is a stand-in: files of the right names so the form
    accepts the path. It could not classify anything, and the video that
    uses it stops before Start.
    """
    for number in range(1, 5):
        for part in range(2):
            _write_fastq_gz(
                root / "sequencing_run" / f"barcode{number:02d}"
                / f"FAX00000_pass_barcode{number:02d}_{part}.fastq.gz",
                seed=f"reads/{number}/{part}")
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        _write(root / "kraken2_db" / name, "stand-in for a Kraken2 database\n")
    # For the command-line scenes, which run in this folder: a config that
    # names the folders above, and the pipeline checkout when there is one
    # beside this repository (or where NMV_PIPELINE points).
    pipeline = Path(os.environ.get("NMV_PIPELINE") or REPO_ROOT.parent / "nanometanf")
    config = {
        "nanopore_output_directory": str(root / "sequencing_run"),
        "kraken_db": str(root / "kraken2_db"),
        "watchlist": {"enabled": True, "builtin": ["cdc_bioterrorism"], "custom": []},
    }
    link = root / "nanometanf"
    if (pipeline / "main.nf").is_file() and not link.exists():
        link.symlink_to(pipeline, target_is_directory=True)
        config["pipeline_source"] = str(link)
    _write(root / "config.yaml", yaml.safe_dump(config, sort_keys=False))


def _write_fastq_gz(path: Path, seed: str, reads: int = 12) -> None:
    rng = random.Random(seed)
    lines = []
    for index in range(reads):
        length = rng.randint(1200, 2600)
        lines += [f"@read_{index}", "".join(rng.choices("ACGT", k=length)),
                  "+", "I" * length]
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 keeps the archive byte-identical between builds.
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(("\n".join(lines) + "\n").encode())


@dataclass(frozen=True)
class Recipe:
    steps: int
    write: Callable[[Path, int], None]
    #: False for a state with no results yet: the app is then started in
    #: its normal mode instead of as a viewer of a results folder.
    viewer: bool = True


RECIPES: dict[str, Recipe] = {
    "detection_run": Recipe(4, _detection_run),
    "all_clear": Recipe(1, _all_clear),
    "too_shallow": Recipe(1, _too_shallow),
    "negative_control": Recipe(1, _negative_control),
    "confirmation": Recipe(1, _confirmation),
    "before_first_run": Recipe(1, _before_first_run, viewer=False),
}
assert set(RECIPES) == set(RECIPE_NAMES)


@dataclass
class StagedDataset:
    name: str
    root: Path
    step: int
    steps: int

    def advance(self, to: Optional[int] = None) -> int:
        """Write the tree as it stands at a later step; returns the step."""
        target = self.step + 1 if to is None else to
        if not 0 <= target < self.steps:
            raise ValueError(
                f"dataset '{self.name}' has steps 0-{self.steps - 1}, not {target}"
            )
        RECIPES[self.name].write(self.root, target)
        backdate(self.root)
        self.step = target
        return target


def backdate(root: Path, age_seconds: float = BACKDATE_SECONDS) -> None:
    """Stamp every staged file as modified ``age_seconds`` ago.

    Links are neither followed nor stamped: a staged folder may link to a
    real checkout, whose files are not ours to touch.
    """
    stamp = time.time() - age_seconds
    for folder, _dirs, files in os.walk(root, followlinks=False):
        for name in files:
            path = os.path.join(folder, name)
            if not os.path.islink(path):
                os.utime(path, (stamp, stamp))


def build(name: str, work_dir: Path, folder: Optional[str] = None) -> StagedDataset:
    """Write a recipe's first step into ``work_dir/<folder or name>``,
    replacing whatever is there."""
    if name not in RECIPES:
        raise ValueError(f"unknown dataset '{name}' (known: {sorted(RECIPES)})")
    root = Path(work_dir) / (folder or name)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    dataset = StagedDataset(name=name, root=root, step=-1, steps=RECIPES[name].steps)
    dataset.advance(0)
    return dataset
