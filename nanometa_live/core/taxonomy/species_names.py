"""Whether two species names are one species, GTDB's letters disregarded.

GTDB splits a genus or species it finds to be several and marks the parts
with letters ("Bacillus_A anthracis", "Escherichia coli_E"). The reference
genome of an on-demand validation is compared by these rules, so that an
answer about another organism is not used. The whole name counts: the
watchlist matcher's normalised form drops a serovar or strain, which is too
wide a match for choosing a genome.
"""

import re
from typing import Any, Dict, Iterable, List

#: GTDB's suffix on a genus or species it has split.
_GTDB_SUFFIX = re.compile(r"(?<=[A-Za-z])_[A-Z]{1,2}(?=\s|$)")


def _folded(name: Any) -> str:
    return " ".join(str(name or "").casefold().split())


def without_suffixes(name: Any) -> str:
    """A name without GTDB's suffixes, as NCBI writes it."""
    return " ".join(_GTDB_SUFFIX.sub("", str(name or "")).split())


def plain_name(name: Any) -> str:
    """A name without GTDB's suffixes, for comparing organisms."""
    return _folded(without_suffixes(name))


def same_species(one: Any, other: Any) -> bool:
    """Whether two names are equal, GTDB's suffixes disregarded on either
    side. An absent name equals nothing."""
    return bool(plain_name(one)) and plain_name(one) == plain_name(other)


def contains_taxon(broader: Any, narrower: Any) -> bool:
    """Whether ``broader`` names a taxon that contains ``narrower``, by name.

    A report row's cumulative reads contain its descendants', so one entry's
    alert has to know which of two matched rows is inside the other
    (``_dedupe_alerts_by_entry``). Kraken2 writes a descendant's name with its
    ancestor's at the front ("Francisella tularensis" and "Francisella
    tularensis subsp. holarctica"), and GTDB's letter suffixes are
    disregarded, so "Escherichia coli" and "Escherichia coli_E" are one name
    here. Two unrelated rows are not in this relation, which is why the rule
    is by name and not by "the row with more reads": a taxid mapping can
    point an entry at a node of another name entirely, and that node is not
    an ancestor of a row carrying the entry's name.
    """
    one, other = plain_name(broader), plain_name(narrower)
    if not one or not other:
        return False
    return one == other or other.startswith(one + " ")


def gtdb_species(row: Dict[str, Any]) -> str:
    """The species of a GTDB search row ("...; s__Bacillus_A anthracis")."""
    for part in str(row.get("gtdbTaxonomy") or "").split(";"):
        if part.strip().startswith("s__"):
            return part.strip()[len("s__"):]
    return ""


def rows_of_species(rows: Iterable[Dict[str, Any]],
                    name: str) -> List[Dict[str, Any]]:
    """The GTDB rows of species ``name``: the one with that very name first,
    then those with the fewest suffixes."""
    found = [(gtdb_species(row), row) for row in rows]
    return [row for species, row in sorted(
        ((s, r) for s, r in found if same_species(s, name)),
        key=lambda pair: (_folded(pair[0]) != _folded(name),
                          len(_GTDB_SUFFIX.findall(pair[0]))))]
