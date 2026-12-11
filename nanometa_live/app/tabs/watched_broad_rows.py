"""Watched families and genera on the Organisms page (design of 2026-12-11).

A report row above species rank counts for a watchlist entry only as the
entry's own row (``core/watchlist/broad_taxa.py``); every other card step
looks at species rows. These helpers hold the pieces the watched cards and the
watched banner share, so ``main_tab_helpers`` stays small. Pure functions.
"""

from nanometa_live.core.taxonomy.ranks import is_above_species_rank
from nanometa_live.core.watchlist.broad_taxa import own_row_lookup


#: The watched banner's footnote: it counts any reads, where the Dashboard
#: banner counts only entries above their alert threshold.
WATCHED_BANNER_FOOTNOTE = (
    "Lists every watchlist hit: species rows, and the own row of a watched "
    "family or genus. The Dashboard banner counts only pathogens above their "
    "alert threshold.")


def is_broad_rank(rank) -> bool:
    """True for a row above species rank (the rule's definition)."""
    return is_above_species_rank(rank)


def broad_rank_codes(ranks) -> frozenset:
    """The rank codes among ``ranks`` (a Series of codes) that are above
    species rank; the codes are few, the rows many."""
    return frozenset(r for r in ranks.unique() if is_broad_rank(r))


def own_row_finder(broad_rows, trust_raw: bool):
    """A function entry -> the detection of the row above species rank that
    the entry is, or None. ``broad_rows``: (name, taxid, reads, detection)."""
    return own_row_lookup(broad_rows, trust_raw)


def larger_detection(species, own):
    """The detection a card counts: the larger of the species step's and the
    entry's own row, the own row on equal reads. None when both are None."""
    if own is None:
        return species
    if species is None or own['reads'] >= species['reads']:
        return own
    return species


def _species_hit(entry, record, trust_raw: bool, gtdb_on: bool) -> bool:
    """Whether the banner's species record is one the entry's species steps
    found: its name or alternative name in the matcher's normalised form, a
    GTDB form of its name, its NCBI taxid (as a raw report taxid only on an
    NCBI database) or the node a mapping gave it."""
    from nanometa_live.app.tabs.watched_names import (
        _gtdb_forms, _normalised_name)
    name = getattr(entry, "name", None) or ""
    alts = getattr(entry, "names_alt", None) or ()
    forms = {_normalised_name(n) for n in (name, *alts)} - {""}
    if _normalised_name(record["name"]) in forms:
        return True
    taxid = getattr(entry, "taxid", None)
    if taxid and record.get("ncbi_taxid") == taxid:
        return True
    if trust_raw and taxid and record.get("taxid") == taxid:
        return True
    if gtdb_on:
        from nanometa_live.core.watchlist.taxonomy_matcher import (
            get_taxonomy_matcher)
        wanted = set(_gtdb_forms(str(name).lower().strip()))
        variants = get_taxonomy_matcher().get_name_variants(record["name"])
        return any(v in wanted for v in variants)
    return False


def with_own_rows(records, kraken_df, entries, trust_raw: bool,
                  gtdb_on: bool):
    """The banner's records plus the watched families and genera whose own
    row carries reads, one entry once.

    Where an entry also has species records, the card counts the larger of
    the two (its own row on equal reads), and so does this list: the own row
    replaces those species records, or is left out when a species record has
    more reads. A species record another entry also matches is kept.
    ``kraken_df`` carries ``taxid_int`` and ``rank_clean``.

    ``_species_hit`` is a second statement of "which species record belongs
    to this entry", beside the card's steps in
    ``get_all_watchlist_with_detection``; the two must agree. It cannot ask
    the card's result: the banner lists rows, the cards one detection per
    entry, and running the card build here would repeat its whole cost.
    """
    col = 'cumul_reads' if 'cumul_reads' in kraken_df.columns else 'reads'
    above = kraken_df[kraken_df['rank_clean'].isin(
        broad_rank_codes(kraken_df['rank_clean']))]
    above = above[above[col].fillna(0).astype(int) > 0]
    if above.empty:
        return records
    broad = []
    for taxid, name, reads, pct, rank in zip(
            above['taxid_int'].tolist(),
            above['name'].fillna('Unknown').tolist(),
            above[col].fillna(0).astype(int).tolist(),
            above['%'].fillna(0.0).tolist(),
            above['rank_clean'].tolist()):
        name = str(name).strip()
        broad.append((name, int(taxid), int(reads), {
            'taxid': int(taxid), 'name': name, 'reads': int(reads),
            'abundance': float(pct), 'rank': rank}))
    lookup = own_row_finder(broad, trust_raw)
    out, added = list(records), set()
    for entry in entries:
        own = lookup(entry)
        if own is None or own['taxid'] in added:
            continue
        mine = [r for r in out if _species_hit(entry, r, trust_raw, gtdb_on)]
        if mine and max(r['reads'] for r in mine) > own['reads']:
            continue
        # A record another entry also matches stays: it is that entry's.
        others = [e for e in entries if e is not entry]
        gone = [m for m in mine if not any(
            _species_hit(o, m, trust_raw, gtdb_on) for o in others)]
        out = [r for r in out if not any(r is m for m in gone)]
        out.append({**own, 'ncbi_taxid': getattr(entry, 'taxid', None)})
        added.add(own['taxid'])
    return out
