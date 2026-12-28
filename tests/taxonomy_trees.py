"""Results trees for the Taxonomy view's tests and oracle.

Each tree is a results folder the Kraken2 loaders read: a flat
``kraken2/<sample>.kraken2.report.txt`` per sample, written from a nested
taxonomy (``Node``) with Kraken2's six columns and two spaces of indentation
per depth. Every file is dated past the loaders' stability window
(``backdate``). The watchlist entries that go with a tree are returned with
it; install them with ``tests.organism_trees.build_watchlist_manager``.

- ``small_tree``: one barcode, NCBI-shaped, every rank from domain to
  subspecies, *F. tularensis* watched (NCBI taxid 263, no database taxid);
- ``gtdb_tree``: one barcode of a flextaxd/GTDB-shaped database: an NCBI
  backbone with a grafted genus, *Bacillus_A anthracis* at database taxid
  4005020, watched as NCBI 1392 with ``db_taxid`` 4005020, read 4 times,
  below the minimum-reads floor of 10 and outside a cap of 10 species;
- ``unreadable_tree``: two barcodes, the second of which holds a report
  that cannot be parsed.
"""

import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

#: Seconds a file is dated back: past the loaders' 1 s stability window.
SETTLED_AGE_S = 30

#: A report the loader cannot parse (``tests/test_unreadable_report.py``).
MALFORMED_REPORT = "this\tis\tnot\na kraken2 report\n" * 5


@dataclass
class Node:
    """One taxon: rank code, taxid, name, reads assigned directly, children."""
    rank: str
    taxid: int
    name: str
    direct: int = 0
    children: List["Node"] = field(default_factory=list)


def _cumulative(node: Node, memo: Optional[Dict[int, int]] = None) -> int:
    """Reads of ``node`` and its descendants; ``memo`` (by ``id``) keeps
    each node's count, so a large tree is summed once."""
    if memo is None:
        memo = {}
    key = id(node)
    if key not in memo:
        memo[key] = node.direct + sum(_cumulative(c, memo) for c in node.children)
    return memo[key]


def report_text(unclassified: int, top: List[Node]) -> str:
    """Kraken2 report text: the unclassified row, root and ``top`` beneath it."""
    root = Node("R", 1, "root", 0, list(top))
    memo: Dict[int, int] = {}
    total = unclassified + _cumulative(root, memo)
    lines = [f"{unclassified * 100 / total:.2f}\t{unclassified}\t{unclassified}"
             f"\tU\t0\tunclassified"]

    def walk(node: Node, depth: int) -> None:
        cumul = memo[id(node)]
        lines.append(f"{cumul * 100 / total:.2f}\t{cumul}\t{node.direct}"
                     f"\t{node.rank}\t{node.taxid}\t{'  ' * depth}{node.name}")
        for child in sorted(node.children, key=lambda c: -memo[id(c)]):
            walk(child, depth + 1)

    walk(root, 0)
    return "\n".join(lines) + "\n"


def write_report(results, sample: str, text: str) -> str:
    path = os.path.join(results, "kraken2", f"{sample}.kraken2.report.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    return path


def backdate(root, age_s: float = SETTLED_AGE_S) -> None:
    """Date every file and folder under ``root`` (and root) ``age_s`` ago."""
    then = time.time() - age_s
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (then, then))
        os.utime(dirpath, (then, then))


def _chain(ranks_names: List[Tuple[str, int, str]], leaf: List[Node]) -> Node:
    """A single line of descent ending in ``leaf``'s nodes."""
    rank, taxid, name = ranks_names[0]
    node = Node(rank, taxid, name)
    node.children = ([_chain(ranks_names[1:], leaf)] if len(ranks_names) > 1
                     else list(leaf))
    return node


def small_taxonomy() -> Tuple[int, List[Node]]:
    """(unclassified reads, top nodes) of the small, NCBI-shaped tree."""
    entero = Node("F", 543, "Enterobacteriaceae", 0, [
        Node("G", 561, "Escherichia", 0, [Node("S", 562, "Escherichia coli", 500)]),
        Node("G", 570, "Klebsiella", 0, [
            Node("S", 573, "Klebsiella pneumoniae", 100)]),
    ])
    gamma = Node("C", 1236, "Gammaproteobacteria", 0, [
        Node("O", 91347, "Enterobacterales", 0, [entero]),
        _chain([("O", 72273, "Thiotrichales"), ("F", 34064, "Francisellaceae"),
                ("G", 262, "Francisella")], [
            Node("S", 263, "Francisella tularensis", 2, [
                Node("S1", 119857, "Francisella tularensis subsp. holarctica", 18)])]),
    ])
    bacteria = Node("D", 2, "Bacteria", 0, [
        Node("P", 1224, "Pseudomonadota", 0, [gamma]),
        _chain([("P", 1239, "Bacillota"), ("C", 91061, "Bacilli"),
                ("O", 1385, "Bacillales"), ("F", 186817, "Bacillaceae"),
                ("G", 1386, "Bacillus")], [Node("S", 1423, "Bacillus subtilis", 260)]),
    ])
    eukaryota = _chain([("D", 2759, "Eukaryota"), ("K", 33208, "Metazoa"),
                        ("P", 7711, "Chordata"), ("C", 40674, "Mammalia"),
                        ("O", 9443, "Primates"), ("F", 9604, "Hominidae"),
                        ("G", 9605, "Homo")], [Node("S", 9606, "Homo sapiens", 20)])
    return 100, [bacteria, eukaryota]


SMALL_WATCHLIST: List[Dict] = [
    {"name": "Francisella tularensis", "taxid": 263, "threat_level": "critical",
     "enabled": True},
]


def gtdb_taxonomy() -> Tuple[int, List[Node]]:
    """(unclassified reads, top nodes) of the flextaxd/GTDB-shaped tree."""
    bacillus = Node("G", 1386, "Bacillus", 0, [
        Node("S", 4005100 + i, f"Bacillus sp{i:03d}", 40 + 5 * i) for i in range(12)])
    bacillus_a = Node("G", 4005000, "Bacillus_A", 0, [
        Node("S", 4005020, "Bacillus_A anthracis", 4),
        Node("S", 4005021, "Bacillus_A cereus", 200)])
    bacillota = _chain([("P", 1239, "Bacillota"), ("C", 91061, "Bacilli"),
                        ("O", 1385, "Bacillales"), ("F", 186817, "Bacillaceae")],
                       [bacillus, bacillus_a])
    pseudo = _chain([("P", 1224, "Pseudomonadota"), ("C", 1236, "Gammaproteobacteria"),
                     ("O", 91347, "Enterobacterales"), ("F", 543, "Enterobacteriaceae"),
                     ("G", 561, "Escherichia")], [Node("S", 562, "Escherichia coli", 300)])
    return 50, [Node("D", 2, "Bacteria", 0, [bacillota, pseudo])]


GTDB_WATCHLIST: List[Dict] = [
    {"name": "Bacillus anthracis", "taxid": 1392, "db_taxid": 4005020,
     "threat_level": "critical", "enabled": True},
]


def small_tree(results, sample: str = "barcode01") -> List[Dict]:
    """Write the small tree under ``results``; return its watchlist entries."""
    write_report(results, sample, report_text(*small_taxonomy()))
    backdate(results)
    return [dict(e) for e in SMALL_WATCHLIST]


def gtdb_tree(results, sample: str = "barcode01") -> List[Dict]:
    """Write the GTDB-shaped tree under ``results``; return its entries."""
    write_report(results, sample, report_text(*gtdb_taxonomy()))
    backdate(results)
    return [dict(e) for e in GTDB_WATCHLIST]


#: NCBI's lineage of *Salmonella* Typhi: a serovar (S2) under a subspecies
#: (S1) under the species, as an NCBI Kraken2 report ranks it.
TYPHI = "Salmonella enterica subsp. enterica serovar Typhi"
PARATYPHI_A = "Salmonella enterica subsp. enterica serovar Paratyphi A"


def serovar_taxonomy() -> Tuple[int, List[Node]]:
    """The small tree with *Salmonella* under Enterobacteriaceae: species
    28901 (S), subspecies enterica 59201 (S1), serovars Typhi 90370 and
    Paratyphi A 54388 (S2)."""
    unclassified, top = small_taxonomy()
    salmonella = Node("G", 590, "Salmonella", 0, [
        Node("S", 28901, "Salmonella enterica", 3, [
            Node("S1", 59201, "Salmonella enterica subsp. enterica", 5, [
                Node("S2", 90370, TYPHI, 40),
                Node("S2", 54388, PARATYPHI_A, 25)])])])
    entero = top[0].children[0].children[0].children[0].children[0]
    assert entero.name == "Enterobacteriaceae"
    entero.children.append(salmonella)
    return unclassified, top


def serovar_tree(results, sample: str = "barcode01") -> List[Dict]:
    """Write the serovar tree under ``results``; return the watched serovar
    Typhi (S2) as its one entry."""
    write_report(results, sample, report_text(*serovar_taxonomy()))
    backdate(results)
    return [{"name": TYPHI, "taxid": 90370, "threat_level": "high", "enabled": True}]


def unreadable_tree(results) -> List[Dict]:
    """barcode01 holds the small tree, barcode02 a report that cannot be
    parsed; no watchlist."""
    write_report(results, "barcode01", report_text(*small_taxonomy()))
    write_report(results, "barcode02", MALFORMED_REPORT)
    backdate(results)
    return []


def unclassified_tree(results, sample: str = "barcode01") -> List[Dict]:
    """One barcode whose reads are all unclassified (root holds none)."""
    write_report(results, sample, "100.00\t500\t500\tU\t0\tunclassified\n"
                                  "0.00\t0\t0\tR\t1\troot\n")
    backdate(results)
    return []


#: Name -> (writer, sample the oracle reads).
TREES = {
    "small": (small_tree, "barcode01"),
    "gtdb": (gtdb_tree, "barcode01"),
    "unreadable": (unreadable_tree, "All Samples"),
}


def config_for(results, kraken_db: Optional[str] = "") -> Dict:
    """The configuration a view of ``results`` is read with."""
    return {"results_output_directory": str(results),
            "results_dir_override": str(results),
            "kraken_db": kraken_db or "",
            "default_reads_per_level": 10}


# --------------------------------------------------------------------------- #
# A tree at scale: 96 barcodes of about 3,100 species, 129 of them watched
# --------------------------------------------------------------------------- #

SCALE_SAMPLES = 96
SCALE_SPECIES = 3_100
SCALE_WATCHED = 129
#: Database taxids of the species (a grafted block, as in a flextaxd build);
#: the ranks above them are numbered from ``SCALE_TAXID_BASES``.
SCALE_SPECIES_BASE = 4_000_000
SCALE_TAXID_BASES = {"G": 3_500_000, "F": 3_400_000, "O": 3_300_000,
                     "C": 3_200_000, "P": 3_100_000}
#: Domains with their NCBI taxids and the share of the phyla each receives.
SCALE_DOMAINS = (("Bacteria", 2, 0.80), ("Archaea", 2157, 0.08),
                 ("Eukaryota", 2759, 0.06), ("Viruses", 10239, 0.06))
#: Mean number of children per parent, from genus (species per genus) up to
#: phylum (classes per phylum); each group size is 1 plus a geometric draw.
SCALE_BRANCHING = (("G", 2.8), ("F", 3.0), ("O", 2.5), ("C", 2.3), ("P", 2.2))
SCALE_SEED = 20261130


@dataclass(frozen=True)
class ScaleTree:
    """A results folder at scale and what goes with it: ``watchlist`` a v2.0
    YAML naming each watched species by its database taxid, ``samples`` the
    barcode names, ``entries`` the same watchlist as entry dicts for
    ``tests.organism_trees.build_watchlist_manager``."""
    results: Path
    watchlist: Path
    samples: List[str]
    entries: List[Dict]


def _group(rng: random.Random, children: List[Tuple], mean: float) -> List[List[Tuple]]:
    """``children`` cut into consecutive groups of 1 plus a geometric draw
    of mean ``mean - 1``."""
    p = 1.0 / mean
    groups, i = [], 0
    while i < len(children):
        size = 1
        while rng.random() > p:
            size += 1
        groups.append(children[i:i + size])
        i += size
    return groups


def scale_lineages(species: int = SCALE_SPECIES, watched: int = SCALE_WATCHED,
                   seed: int = SCALE_SEED) -> List[Tuple[Tuple[str, int, str], ...]]:
    """One lineage per species, domain first: ``(rank, taxid, name)`` for
    D, P, C, O, F, G and S. Every ``species // watched``-th species (up to
    ``watched``) is named "Watched organism NNN"."""
    rng = random.Random(seed)
    step = max(1, species // max(1, watched))
    leaves: List[Tuple] = []
    for i in range(species):
        k = i // step
        watched_name = i % step == 0 and k < watched
        leaves.append((("S", SCALE_SPECIES_BASE + i,
                        f"Watched organism {k:03d}" if watched_name else f"sp{i:05d}"),))
    level = leaves
    for rank, mean in SCALE_BRANCHING:
        groups = _group(rng, level, mean)
        level = [(((rank, SCALE_TAXID_BASES[rank] + j, f"{rank}{j:04d}"),) + tuple(group))
                 for j, group in enumerate(groups)]
    out = []
    start = 0
    for d, (name, taxid, share) in enumerate(SCALE_DOMAINS):
        end = len(level) if d == len(SCALE_DOMAINS) - 1 else start + max(1, round(share * len(level)))
        for phylum in level[start:end]:
            out.extend(_lineages_of(phylum, (("D", taxid, name),)))
        start = end
    return out


def _lineages_of(node: Tuple, above: Tuple) -> List[Tuple]:
    """Flatten a nested ``(head, *children)`` group into lineages."""
    head, children = node[0], node[1:]
    if not children:
        return [above + (head,)]
    out = []
    for child in children:
        out.extend(_lineages_of(child, above + (head,)))
    return out


def _named(lineage: Tuple[Tuple[str, int, str], ...]) -> Tuple[Tuple[str, int, str], ...]:
    """Readable names: a genus is "Genus<n>", a species "<genus> <epithet>"."""
    genus = lineage[-2][2].replace("G", "Genus", 1)
    out = []
    for rank, taxid, name in lineage:
        if rank == "G":
            name = genus
        elif rank == "S" and not name.startswith("Watched"):
            name = f"{genus} {name}"
        elif rank in ("P", "C", "O", "F"):
            name = {"P": "Phylum", "C": "Class", "O": "Order", "F": "Family"}[rank] + name[1:]
        out.append((rank, taxid, name))
    return tuple(out)


def scale_report(lineages, seed: int) -> str:
    """One barcode's report: each species read a heavy-tailed number of
    times (at least once), drawn with ``seed``."""
    rng = random.Random(seed)
    nodes: Dict[int, Node] = {}
    top: List[Node] = []
    for lineage in lineages:
        parent: Optional[Node] = None
        for rank, taxid, name in lineage:
            node = nodes.get(taxid)
            if node is None:
                node = nodes[taxid] = Node(rank, taxid, name)
                (parent.children if parent is not None else top).append(node)
            parent = node
        parent.direct = min(50_000, int(rng.paretovariate(1.0)))
    return report_text(sum(n.direct for n in nodes.values()) // 10 + 1, top)


def scale_tree(root: Path, samples: int = SCALE_SAMPLES, species: int = SCALE_SPECIES,
               watched: int = SCALE_WATCHED) -> ScaleTree:
    """``samples`` barcodes (barcode01 ...) under ``root/results``, each a
    report of the same ``species`` species in D > P > C > O > F > G > S
    lineages (about 1,100 genera, 370 families, 150 orders, 65 classes and
    30 phyla at the defaults) with its own read counts, and ``watched`` of
    the species on a watchlist by database taxid (``root/watchlist.yaml``).

    Sample detection on this tree raises the loader caches' capacity for the
    rest of the process; a caller that is not a test (whose autouse fixture
    restores it) restores ``loader_utils.CACHE_MAX_ENTRIES`` and
    ``classification_loaders._REPORT_FRAME_CACHE_MAX`` itself.
    """
    import yaml
    root = Path(root)
    results = root / "results"
    lineages = [_named(lin) for lin in scale_lineages(species, watched)]
    names = [f"barcode{j:02d}" for j in range(1, samples + 1)]
    for j, sample in enumerate(names):
        write_report(str(results), sample, scale_report(lineages, SCALE_SEED + j))
    backdate(results)
    levels = ("critical", "high", "moderate", "low")
    watched_species = [lin[-1] for lin in lineages if lin[-1][2].startswith("Watched")]
    entries = [{"taxid": taxid, "db_taxid": taxid, "name": name,
                "threat_level": levels[i % 4], "enabled": True, "alert_threshold": 10}
               for i, (_rank, taxid, name) in enumerate(watched_species)]
    watchlist = root / "watchlist.yaml"
    watchlist.write_text(yaml.safe_dump({
        "version": "2.0",
        "metadata": {"name": "Taxonomy scale watchlist",
                     "description": "Generated by tests/taxonomy_trees.py"},
        "pathogens": [{"name": e["name"], "db_taxid": e["db_taxid"],
                       "common_name": f"Watched agent {i:03d}",
                       "threat_level": e["threat_level"], "alert_threshold": 10}
                      for i, e in enumerate(entries)],
    }, sort_keys=False))
    return ScaleTree(results, watchlist, names, entries)
