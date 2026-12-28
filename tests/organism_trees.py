"""Generated Kraken2 reports, results trees and watchlists for the Organisms page.

Plain functions without pytest fixtures, so any test module can import them
(``from tests.organism_trees import write_results_tree``). The reports have
the shape Kraken2 writes: an unclassified row, root, one domain, then
families, genera, species and optional subspecies depth first, each level
ordered by clade reads; ``%`` is the clade share of all reads with two
decimals and ``cumul_reads`` is the node plus its descendants. Species read
counts follow a heavy-tailed distribution, so many species share small
counts (ties in ``cumul_reads`` are the normal case, as in a real report).

A 3,100-species report is built in a few milliseconds.
"""

import json
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd

DOMAIN_TAXID = 2
FAMILY_BASE = 100_000
GENUS_BASE = 200_000
SPECIES_BASE = 1_000_000
SUBSPECIES_BASE = 3_000_000

#: Age given to written files so the loaders' stability window accepts them.
SETTLED_AGE_S = 30.0


@dataclass(frozen=True)
class WatchedTaxon:
    """A watched organism placed in a generated report.

    ``taxid`` is the report (database) taxid; ``ncbi_taxid`` is the taxid the
    watchlist entry carries, the same as ``taxid`` unless given. A rank of
    ``S1`` places the taxon as a subspecies under the report's first species.
    ``reads`` of 0 leaves the taxon out of the report (watched, absent).
    """
    taxid: int
    name: str
    reads: int
    rank: str = "S"
    ncbi_taxid: Optional[int] = None
    threat_level: str = "high"
    alert_threshold: int = 10
    use_db_taxid: bool = False

    @property
    def entry_taxid(self) -> int:
        return self.ncbi_taxid if self.ncbi_taxid is not None else self.taxid


@dataclass
class _Node:
    taxid: int
    name: str
    rank: str
    direct: int
    children: List["_Node"]
    cumul: int = 0


@dataclass(frozen=True)
class ReportRow:
    pct: float
    cumul: int
    direct: int
    rank: str
    taxid: int
    name: str
    depth: int
    parent_taxid: int


def _species_reads(rng: random.Random) -> int:
    return min(50_000, int(rng.paretovariate(1.0)))


def _build_genera(rng, n_species, n_genera, n_families, subspecies, watched):
    families = [_Node(FAMILY_BASE + i, f"Family{i:04d}aceae", "F",
                      rng.randrange(0, 3), []) for i in range(n_families)]
    genera = [_Node(GENUS_BASE + i, f"Genus{i:04d}", "G", 0, [])
              for i in range(n_genera)]
    for i, genus in enumerate(genera):
        fam = i if i < n_families else rng.randrange(n_families)
        families[fam].children.append(genus)
    # A tenth of the genera carry no species: identifications at genus only.
    with_species = max(1, n_genera - n_genera // 10)
    species = []
    for i in range(n_species):
        g = i if i < with_species else rng.randrange(with_species)
        sp = _Node(SPECIES_BASE + i, f"{genera[g].name} sp{i:05d}", "S",
                   _species_reads(rng), [])
        if i < subspecies and sp.direct >= 3:
            a = rng.randint(1, sp.direct // 2)
            sp.children = [
                _Node(SUBSPECIES_BASE + 2 * i, f"{sp.name} subsp. a", "S1", a, []),
                _Node(SUBSPECIES_BASE + 2 * i + 1, f"{sp.name} subsp. b", "S1",
                      1, []),
            ]
            sp.direct -= a + 1
        genera[g].children.append(sp)
        species.append(sp)
    for g, genus in enumerate(genera):
        genus.direct = (rng.randint(1, 50) if not genus.children
                        else rng.randrange(0, 5))
    for k, w in enumerate(watched):
        if w.reads <= 0:
            continue
        node = _Node(w.taxid, w.name, w.rank, w.reads, [])
        if w.rank == "S" or not species:
            genera[k % n_genera].children.append(node)
        else:
            species[0].children.append(node)
    return families


def _fill_cumul(node: _Node) -> int:
    node.cumul = node.direct + sum(_fill_cumul(c) for c in node.children)
    return node.cumul


def _walk(node: _Node, depth: int, parent: int, total: int, out: list,
          noise=None) -> None:
    pct = round(100.0 * node.cumul / total, 2) if total else 0.0
    if noise is not None:
        pct = min(100.0, round(pct * noise(), 2))
    out.append(ReportRow(pct, node.cumul, node.direct, node.rank, node.taxid,
                         node.name, depth, parent))
    # Kraken2 lists children by clade reads; ties keep their creation order.
    for child in sorted(node.children, key=lambda c: -c.cumul):
        _walk(child, depth + 1, node.taxid, total, out, noise)


def report_rows(n_species: int, n_genera: int, n_families: int, *,
                seed: int = 0, subspecies: int = 0,
                watched: Sequence[WatchedTaxon] = (),
                unclassified: Optional[int] = None,
                percent_noise: float = 0.0) -> List[ReportRow]:
    """The rows of one generated report, in report order.

    ``subspecies`` gives that many of the first species two ``S1`` children
    (when the species has at least 3 reads). ``unclassified`` defaults to a
    tenth of the classified reads plus one. ``percent_noise`` above 0
    multiplies each row's ``%`` by a factor drawn from 1 - noise to
    1 + noise (capped at 100), so ``%`` is no longer monotone in
    ``cumul_reads``: no loader path produces such a frame (Kraken2, the
    loader's aggregate and the canonical JSON all derive ``%`` from the clade
    count), but a hand-edited report could. The reads are unchanged.
    """
    rng = random.Random(seed)
    families = _build_genera(rng, n_species, max(1, n_genera),
                             max(1, n_families), subspecies, watched)
    domain = _Node(DOMAIN_TAXID, "Bacteria", "D", rng.randrange(0, 10), families)
    root = _Node(1, "root", "R", rng.randrange(0, 10), [domain])
    classified = _fill_cumul(root)
    unclassified = classified // 10 + 1 if unclassified is None else unclassified
    total = classified + unclassified
    pct_u = round(100.0 * unclassified / total, 2) if total else 0.0
    out = [ReportRow(pct_u, unclassified, unclassified, "U", 0,
                     "unclassified", 0, 0)]
    noise = None
    if percent_noise > 0:
        noise_rng = random.Random(seed + 1_000_003)
        noise = lambda: noise_rng.uniform(1 - percent_noise,  # noqa: E731
                                          1 + percent_noise)
    _walk(root, 0, 0, total, out, noise)
    return out


def report_text(rows: Iterable[ReportRow]) -> str:
    """Kraken2 report text (six tab-separated columns, names indented)."""
    return "".join(
        f"{r.pct:6.2f}\t{r.cumul}\t{r.direct}\t{r.rank}\t{r.taxid}\t"
        f"{'  ' * r.depth}{r.name}\n" for r in rows)


def report_frame(rows: Iterable[ReportRow]) -> pd.DataFrame:
    """The frame the loader parses from ``report_text(rows)``."""
    rows = list(rows)
    return pd.DataFrame({
        "%": [r.pct for r in rows],
        "cumul_reads": [r.cumul for r in rows],
        "reads": [r.direct for r in rows],
        "rank": [r.rank for r in rows],
        "taxid": [r.taxid for r in rows],
        "name": [f"{'  ' * r.depth}{r.name}" for r in rows],
        "parent_taxid": [r.parent_taxid for r in rows],
    })


def kraken_report(n_species: int, n_genera: int, n_families: int,
                  **kwargs: Any) -> str:
    """``report_text(report_rows(...))``."""
    return report_text(report_rows(n_species, n_genera, n_families, **kwargs))


def backdate(root: os.PathLike, age_s: float = SETTLED_AGE_S) -> None:
    """Set every file and directory under ``root`` (and root) to ``age_s`` ago."""
    then = time.time() - age_s
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (then, then))
        os.utime(dirpath, (then, then))


def write_results_tree(root: os.PathLike, samples: Sequence[str],
                       n_species: int, n_genera: int, n_families: int, *,
                       seed: int = 0, subspecies: int = 0,
                       watched: Sequence[WatchedTaxon] = (),
                       settled: bool = True,
                       percent_noise: float = 0.0) -> Path:
    """Write ``<root>/results/kraken2/<sample>.kraken2.report.txt`` per sample.

    Each sample gets its own seed (``seed`` plus its index). With
    ``settled`` every file is back-dated so the loaders read it at once.
    Returns the results directory.
    """
    results = Path(root) / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True, exist_ok=True)
    for i, sample in enumerate(samples):
        (kraken / f"{sample}.kraken2.report.txt").write_text(kraken_report(
            n_species, n_genera, n_families, seed=seed + i,
            subspecies=subspecies, watched=watched,
            percent_noise=percent_noise))
    if settled:
        backdate(results)
    return results


def write_blast_result(results: os.PathLike, sample: str, taxid: int,
                       reads: int, hits: int, *, identity: float = 98.0,
                       stats: bool = True, status: Optional[str] = None
                       ) -> None:
    """A pair's BLAST files as BLASTN_VALIDATION publishes them: one hit per
    confirmed read, and the figures beside them (``stats``). ``status`` is
    the pipeline's own verdict, by default as it gives it (confirmed from a
    share of 50%), which the dashboard does not read."""
    folder = Path(results) / "validation" / "blast"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{sample}_taxid{taxid}"
    (folder / f"{stem}.blast.tsv").write_text("".join(
        f"read{i}\tref\t{identity}\t500\t10\t0\t1\t500\t1\t500\t1e-50\t900"
        "\t500\t100000\t99\n" for i in range(hits)))
    if stats:
        (folder / f"{stem}.blast_stats.json").write_text(json.dumps({
            "sample_id": sample, "taxid": taxid, "total_reads": reads,
            "blast_hits": hits, "hit_rate": hits / reads,
            "avg_identity": identity, "avg_coverage": 0.99,
            "validation_status": status or (
                "confirmed" if hits / reads >= 0.5 and hits >= 10
                else "uncertain")}))


def watchlist_entries(watched: Sequence[WatchedTaxon]) -> List[Dict[str, Any]]:
    """Entry dicts for ``WatchlistManager.add_custom_entry``.

    An entry names its report taxid as ``db_taxid`` when ``use_db_taxid`` is
    set or when its NCBI taxid differs from the report taxid.
    """
    out = []
    for w in watched:
        entry = {"taxid": w.entry_taxid, "name": w.name,
                 "threat_level": w.threat_level, "enabled": True,
                 "alert_threshold": w.alert_threshold}
        if w.use_db_taxid or w.entry_taxid != w.taxid:
            entry["db_taxid"] = w.taxid
        out.append(entry)
    return out


def scale_watchlist(n: int, *, base_taxid: int = 4_000_000,
                    reads=lambda i: 40 + (i * 7) % 400) -> List[WatchedTaxon]:
    """``n`` watched taxa at database taxids from ``base_taxid``."""
    levels = ("critical", "high", "moderate", "low")
    return [WatchedTaxon(base_taxid + i, f"Watched organism {i:03d}", reads(i),
                         threat_level=levels[i % 4], use_db_taxid=True)
            for i in range(n)]


def build_watchlist_manager(entries: Sequence[Dict[str, Any]]):
    """A loaded ``WatchlistManager`` holding ``entries`` (nothing written).

    Install it as the process singleton with
    ``monkeypatch.setattr(watchlist_manager, "_watchlist_manager", m)`` so
    the test's monkeypatch restores the previous singleton afterwards.
    """
    from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager
    manager = WatchlistManager()
    for entry in entries:
        manager.add_custom_entry(dict(entry))
    manager._loaded = True
    return manager


def service_for(manager):
    """A read-only ``WatchlistService`` over ``manager`` whose state is what
    the manager holds, so its operations change that manager (in memory,
    no state file). Install it with
    ``monkeypatch.setattr(service_module, "_service", service_for(m))``:
    Dash's watchlist changes go through the process's service (plan 4d)."""
    from nanometa_live.core.watchlist.service import (
        WatchlistService, state_from_manager)
    service = WatchlistService(read_only=True, manager=manager)
    service._state = state_from_manager(manager)
    return service
