"""Under which taxids of the report an organism's validation result stands.

nanometanf names a result by the report taxid it checked. That is the
organism's node in the loaded database; the NCBI taxid of a watchlist entry
is the same number only sometimes. On a database whose taxids are not NCBI's
the number may be any organism's node, and on one whose taxids are NCBI's
several entries can share it: *E. coli*, *E. coli_E* and *E. coli_F* are the
nodes 562, 4001001 and 4001002 of one NCBI taxid, and a check of node 562
says nothing about the other two. A result shown for the wrong organism is a
confirmation nobody made, so a number is tried only where it can be no other
organism's.

The one rule of the organism's card, its alert and its report, and of the
loader that marks a watched organism without a result.
"""
from typing import Any, Container, FrozenSet, Iterable, Optional, Tuple

from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid


def validation_taxids(*, counted: Any, db_taxid: Any, ncbi: Any,
                      taxids_are_ncbi: bool,
                      others: Container[int] = frozenset()
                      ) -> Tuple[int, ...]:
    """The taxids a result of one organism can stand under, in order.

    ``counted`` is the report taxid its reads are counted under, None when
    none are, and ``db_taxid`` the database node its entry names, if any. An
    entry that names none has the node the taxid mapping gives for ``ncbi``,
    its NCBI taxid; where its reads are counted under another taxid that node
    is another organism's. ``ncbi`` itself is tried only on a database whose
    taxids are NCBI's, for an entry without a node of either kind, and when
    ``others`` does not hold it: the taxids of the report's rows and the
    nodes of the watched entries (``entry_nodes``), as far as the caller
    knows them. A synthetic number is no report's taxid.
    """
    numbers = [int(n) for n in (counted, db_taxid) if is_real_ncbi_taxid(n)]
    node = entry_node(db_taxid, ncbi)
    if not numbers and is_real_ncbi_taxid(node):
        numbers.append(node)
    if (taxids_are_ncbi and is_real_ncbi_taxid(ncbi)
            and not is_real_ncbi_taxid(node) and int(ncbi) not in others):
        numbers.append(int(ncbi))
    return tuple(dict.fromkeys(numbers))


def entry_node(db_taxid: Any, ncbi: Any) -> Optional[int]:
    """A watched entry's node in the loaded database: the one it names, else
    the one the taxid mapping gives for its NCBI taxid, else None."""
    try:
        if db_taxid:
            return int(db_taxid)
        collection = taxid_mapping.get_mapping_collection()
        mapping = (collection.mappings.get(int(ncbi))
                   if collection is not None else None)
        return int(mapping.db_taxid)
    except (TypeError, ValueError, AttributeError):
        return None


def entry_nodes(entries: Iterable[Any]) -> FrozenSet[int]:
    """The nodes of the watched ``entries`` in the loaded database."""
    nodes = (entry_node(getattr(e, "db_taxid", None), e.taxid)
             for e in entries)
    return frozenset(n for n in nodes if n is not None)
