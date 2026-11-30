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
import time
from dataclasses import dataclass, field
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


def _cumulative(node: Node) -> int:
    return node.direct + sum(_cumulative(c) for c in node.children)


def report_text(unclassified: int, top: List[Node]) -> str:
    """Kraken2 report text: the unclassified row, root and ``top`` beneath it."""
    root = Node("R", 1, "root", 0, list(top))
    total = unclassified + _cumulative(root)
    lines = [f"{unclassified * 100 / total:.2f}\t{unclassified}\t{unclassified}"
             f"\tU\t0\tunclassified"]

    def walk(node: Node, depth: int) -> None:
        cumul = _cumulative(node)
        lines.append(f"{cumul * 100 / total:.2f}\t{cumul}\t{node.direct}"
                     f"\t{node.rank}\t{node.taxid}\t{'  ' * depth}{node.name}")
        for child in sorted(node.children, key=lambda c: -_cumulative(c)):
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
