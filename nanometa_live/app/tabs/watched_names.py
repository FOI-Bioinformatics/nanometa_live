"""Name matching of the Organisms page's watched cards and banner.

The cards match a watchlist entry to a report row by taxid first and by
name after; these are the name forms they compare, each from the
definition the verdict's matcher (``TaxonomyMatcher``) uses, so that a
card and the verdict agree on a row that only a name can find. Split out of
``main_tab_helpers``; pure functions over names and rows.
"""


def _normalised_name(name) -> str:
    """A name in the verdict matcher's normalised form (its exact and
    alternative-name tiers compare these)."""
    from nanometa_live.core.watchlist.taxonomy_matcher import (
        get_taxonomy_matcher,
    )
    return get_taxonomy_matcher().normalize_name(str(name or ""))


def _normalised_name_forms(entries) -> set:
    """The normalised forms of the entries' names and alternative names."""
    return {form for entry in entries
            for name in (getattr(entry, "name", None),
                         *(getattr(entry, "names_alt", None) or ()))
            for form in (_normalised_name(name),) if form}


def _gtdb_forms(name: str) -> list:
    """The GTDB genus-suffix forms of an entry's whole name: the genus
    suffixed, every other word kept ("bacillus_a anthracis" for a binomial,
    from the definition the verdict's entry index uses;
    "bacillus_a anthracis str. ames" for a longer name, never cut to its
    binomial, which gave a strain entry its species' grafted row)."""
    from nanometa_live.core.watchlist.taxonomy_matcher import TaxonomyMatcher
    words = " ".join(str(name or "").split()).lower().split(" ")
    if len(words) < 2 or not words[0]:
        return []
    if len(words) == 2:
        return TaxonomyMatcher._gtdb_genus_variants(name)
    rest = " ".join(words[1:])
    out = []
    for letter in "abcdefghijklmnopqrstuvwxyz":
        genus = f"{words[0]}_{letter}"
        out += [f"{genus} {rest}", f"{genus}_{rest.replace(' ', '_')}",
                f"s__{genus}_{rest.replace(' ', '_')}"]
    return out


def _row_variant_lookup(named_rows) -> dict:
    """Each report row's name variants (the verdict's row-side forms) ->
    its detection; the row with the most reads where two share a form."""
    from nanometa_live.core.watchlist.taxonomy_matcher import (
        get_taxonomy_matcher,
    )
    matcher = get_taxonomy_matcher()
    out = {}
    for name, detection in named_rows:
        forms = set(matcher.get_name_variants(name))
        forms.add(" ".join(str(name).split()).lower())
        for variant in forms:
            held = out.get(variant)
            if held is None or detection['reads'] > held['reads']:
                out[variant] = detection
    return out


def _gtdb_variant_detection(name, lookup) -> dict:
    """The detection of a report row named by one of ``name``'s GTDB
    genus-suffix forms, or None (the most reads among several)."""
    hits = [lookup[v] for v in _gtdb_forms(name or '') if v in lookup]
    return max(hits, key=lambda d: d['reads']) if hits else None
