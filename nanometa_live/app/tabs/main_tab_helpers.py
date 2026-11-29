"""
Pure helpers for the Main (Organisms) results tab.

Extracted from main_tab.py so the registration function there stays focused on
Dash callback declarations. These functions hold the watchlist/detection logic
that takes plain data (a kraken DataFrame, a watchlist list) and returns plain
data -- no Dash ``app`` capture -- so they are unit-testable in isolation.

main_tab.py re-exports these names for backward compatibility.
"""

import logging

import pandas as pd

from nanometa_live.core.taxonomy.ranks import is_species_rank, count_organisms_found  # noqa: F401  (re-exported)
from dash import html
from nanometa_live.core.utils.validation_levels import (
    BLAST_LEVEL_LABELS, validation_level)
import dash_bootstrap_components as dbc

from nanometa_live.app.tabs.dashboard_helpers import DEFAULT_LOW_READ_FLOOR
from nanometa_live.core.taxonomy.database_profile import profile_flags
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    get_watchlist_manager,
)


def render_validation_results_card(result):
    """Build the on-demand-validation results Card from a ValidationResult.

    Pure (no I/O) so the background validation callback can build its final
    display from data and this stays unit-testable. ``result`` is a
    ValidationResult (or any object exposing validation_rate, validated_reads,
    avg_identity, extracted_reads, total_classified_reads).
    """
    rate = result.validation_rate
    level = validation_level(rate, True)
    badge_label = BLAST_LEVEL_LABELS[level]
    badge_color = {
        "validated": "success",
        "partial": "warning",
        "failed": "danger",
    }[level]
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-check-circle-fill text-success me-2"),
            html.Strong("Validation Results"),
        ]),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    html.H4(f"{rate:.1f}%", className="text-success mb-0"),
                    html.Small("Validation Rate", className="text-muted"),
                ], className="text-center"),
                dbc.Col([
                    html.H4(f"{result.validated_reads:,}", className="text-primary mb-0"),
                    html.Small("Validated Reads", className="text-muted"),
                ], className="text-center"),
                dbc.Col([
                    html.H4(f"{result.avg_identity:.1f}%", className="text-info mb-0"),
                    html.Small("Avg Identity", className="text-muted"),
                ], className="text-center"),
            ], className="mb-3"),
            html.Div([
                dbc.Badge(badge_label, color=badge_color, className="me-2"),
                html.Small(
                    f"{result.extracted_reads:,} reads extracted from "
                    f"{result.total_classified_reads:,} classified",
                    className="text-muted",
                ),
            ]),
        ]),
    ])


def validation_store_entry(result, taxid, name):
    """Plain-dict summary of a validation result for the results Store."""
    return {
        "taxid": taxid,
        "name": name,
        "validation_rate": result.validation_rate,
        "validated_reads": result.validated_reads,
        "extracted_reads": result.extracted_reads,
        "avg_identity": result.avg_identity,
        "success": True,
    }


def species_in_watchlist(taxid: int, watchlist: list) -> bool:
    """Check if a species is in the watchlist by taxid."""
    if not watchlist:
        return False
    return any(s.get("taxid") == taxid for s in watchlist)


def add_species_to_watchlist(species: dict, watchlist: list) -> list:
    """Add a species to the watchlist."""
    if not watchlist:
        watchlist = []
    # Avoid duplicates by taxid
    if species.get("taxid") and species_in_watchlist(species["taxid"], watchlist):
        return watchlist
    return watchlist + [species]


def remove_species_from_watchlist(taxid: int, watchlist: list) -> list:
    """Remove a species from the watchlist by taxid."""
    if not watchlist:
        return []
    return [s for s in watchlist if s.get("taxid") != taxid]


def filter_detected_species(kraken_df, watchlist: list, entries_snapshot=None,
                            profile=None) -> list:
    """
    Filter detected species from kraken data that are in the watchlist.

    Uses proper taxid mapping to handle GTDB and custom Kraken2 databases
    where taxids differ from NCBI taxids.

    Returns only SPECIES-level entries that are DETECTED (have reads > 0).
    Filters out higher taxonomic ranks (class, order, family, etc.) to avoid
    false positives from parent taxa.

    ``profile`` is the database's flags as ``loaded_database_flags`` returns
    them; None reads this process's loaded profile (a background worker
    holds none, so its caller passes the main process's).
    """
    if kraken_df is None or kraken_df.empty:
        return []

    # Get WatchlistManager and active entries (the snapshot stands in for
    # the empty singleton of a background worker).
    manager = get_watchlist_manager()
    active_entries = manager.get_active_entries()
    if not active_entries and entries_snapshot:
        active_entries = _entries_from_snapshot(entries_snapshot)

    # Guard on BOTH sources, matching get_all_watchlist_with_detection. The
    # two are required to agree -- this function drives the alert banner and
    # that one drives the cards -- and guarding on the legacy `watchlist`
    # argument alone made them disagree: with an empty store but a populated
    # manager, the cards showed detections while the banner stayed silent.
    if not active_entries and not watchlist:
        return []

    # Get taxid mapping collection for proper db_taxid -> ncbi_taxid lookup
    from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
    mapping_collection = get_mapping_collection()

    # Reverse mapping: Kraken2 db_taxid -> watchlist key. Critical for GTDB
    # and flextaxd databases, where the report's taxid is not the NCBI one.
    # Shared with the detection path so the two cannot drift; the helper
    # returns every entry that resolves to a node, of which this only needs
    # one -- membership in all_ncbi_taxids is what the mask tests. A key is
    # an entry's identity key, which is not its NCBI taxid for a forked
    # entry (an int) or a snapshot entry (a (taxid, db_taxid) pair), so the
    # entry's own taxid is taken. Taking the key made a grafted entry
    # (B. anthracis at db 4005020) invisible here in a background worker.
    def _ncbi_taxid_of(key):
        entry = active_entries.get(key)
        return entry.taxid if entry is not None and entry.taxid else key

    db_to_ncbi = {
        node: _ncbi_taxid_of(keys[0])
        for node, keys in WatchlistManager._build_db_taxid_index(
            active_entries, mapping_collection
        ).items()
    }

    # Collect NCBI taxids from active watchlist entries
    ncbi_taxids = {e.taxid for e in active_entries.values() if e.taxid}
    active_names = {e.name.lower().strip() for e in active_entries.values()}

    # Also include legacy watchlist taxids/names
    legacy_taxids = {s.get("taxid") for s in watchlist if s.get("taxid")}
    legacy_names = {s.get("name", "").lower().strip() for s in watchlist if s.get("name")}

    all_ncbi_taxids = ncbi_taxids | legacy_taxids
    all_names = active_names | legacy_names
    # The entries' names and alternative names, compared as the verdict's
    # matcher compares them (its normalised form).
    alt_forms = _normalised_name_forms(active_entries.values())
    trust_raw, gtdb_on = profile_flags(profile)

    # Prepare kraken data for matching
    kraken_df = kraken_df.copy()
    kraken_df['taxid_int'] = kraken_df['taxid'].fillna(0).astype(int)
    kraken_df['name_lower'] = kraken_df['name'].fillna('').str.lower().str.strip()
    kraken_df['rank_clean'] = kraken_df['rank'].fillna('').str.strip()

    # Species and the subspecies ranks below it, from the shared definition --
    # this list was {'S','S1','S2'} while every other consumer used == "S",
    # so a subspecies was watchable here and invisible to the verdict banner.
    species_mask = kraken_df['rank_clean'].map(is_species_rank)
    species_df = kraken_df[species_mask]

    if species_df.empty:
        return []

    # Map Kraken2 taxids to NCBI taxids for comparison
    # This handles GTDB databases where db_taxid != ncbi_taxid
    species_df = species_df.copy()
    species_df['mapped_ncbi_taxid'] = species_df['taxid_int'].map(
        lambda x: db_to_ncbi.get(x, x)  # Use mapped taxid if available, else original
    )

    # Match by:
    # 1. Mapped NCBI taxid (handles GTDB -> NCBI mapping): a node mapped to
    #    an entry, never the unmapped taxid standing in for itself
    # 2. Direct Kraken2 taxid, only on a database whose profile says its
    #    taxids are NCBI's (on a GTDB database row 1392 is not B. anthracis)
    # 3. Name matching (fallback, less reliable)
    mapped = species_df['taxid_int'].map(lambda x: db_to_ncbi.get(x))
    mask = mapped.isin(all_ncbi_taxids) | species_df['name_lower'].isin(
        all_names)
    if trust_raw:
        mask = mask | species_df['taxid_int'].isin(all_ncbi_taxids)
    # 3b. An entry's name or alternative name (``names_alt``) in the
    #     verdict matcher's normalised form, as the cards match it.
    if alt_forms:
        mask = mask | species_df['name'].fillna('').map(
            _normalised_name).isin(alt_forms)
    # 4. A GTDB genus-suffix form of a watched name, as the cards match it.
    if gtdb_on:
        forms = {v for n in all_names for v in _gtdb_forms(n)}
        if forms:
            from nanometa_live.core.watchlist.taxonomy_matcher import (
                get_taxonomy_matcher,
            )
            matcher = get_taxonomy_matcher()
            mask = mask | species_df['name'].fillna('').map(
                lambda n: any(v in forms
                              for v in matcher.get_name_variants(n)))
    matched_df = species_df[mask]

    # Detection means "actually saw reads classify here". Use cumul_reads
    # so the badge count survives the F1-audit degenerate case (every
    # read parked at root rank collapses the per-rank ``reads`` column
    # to zero). Filter out zero-read placeholder rows so the badge
    # number agrees with the cards' Detected/Not-Detected split.
    cumul_col = 'cumul_reads' if 'cumul_reads' in matched_df.columns else 'reads'
    matched_df = matched_df[matched_df[cumul_col].fillna(0).astype(int) > 0]

    if matched_df.empty:
        return []

    # Convert to list of dicts, preserving the original Kraken2 taxid
    result_df = pd.DataFrame({
        'taxid': matched_df['taxid_int'],  # Original Kraken2 taxid for display
        'ncbi_taxid': matched_df['mapped_ncbi_taxid'],  # Mapped NCBI taxid
        'name': matched_df['name'].fillna('Unknown'),
        'reads': matched_df[cumul_col].fillna(0).astype(int),
        'abundance': matched_df['%'].fillna(0.0).astype(float),
        'rank': matched_df['rank_clean']
    })
    return result_df.to_dict('records')


def _entries_from_snapshot(entries_snapshot):
    """Active entries rebuilt from the ``watchlist-entries-snapshot`` Store.

    A background worker's WatchlistManager singleton is empty (CLAUDE.md,
    "Background callback isolation"); the snapshot is the main process's
    copy. Keyed like the manager, by (taxid, db_taxid), so entries sharing
    an NCBI taxid stay distinct. Disabled entries are left out.
    """
    from types import SimpleNamespace
    out = {}
    for e in entries_snapshot or []:
        if not e.get("enabled", True):
            continue
        level = e.get("threat_level")
        key = e.get("manager_key")
        if key is None:
            key = (e.get("taxid"), e.get("db_taxid"))
        out[key] = SimpleNamespace(
            taxid=e.get("taxid"),
            db_taxid=e.get("db_taxid"),
            name=e.get("name", ""),
            names_alt=e.get("names_alt", []),
            threat_level=SimpleNamespace(value=level) if level else None,
            category=e.get("category") or "custom",
            organism_type=e.get("organism_type"),
            annotation=e.get("annotation") or "",
            enabled=True,
        )
    return out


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


def _counted_taxid(detection):
    """The report taxid of the row a watched card counts (None: no row with
    reads). The one decision of which row an entry counts: the card, the
    list's watched mark and the pathogen report read it from the card."""
    if detection is None or detection['reads'] <= 0:
        return None
    return detection['taxid']


def _shown_taxid(counted, db_taxid, ncbi_taxid, trust_raw):
    """The taxid a watched card carries: the row it counts, else the
    entry's database taxid, else its NCBI taxid on an NCBI database only
    (elsewhere that number is another organism's report taxid), else None."""
    if counted is not None:
        return counted
    if db_taxid:
        return int(db_taxid)
    return ncbi_taxid if trust_raw else None


def get_all_watchlist_with_detection(kraken_df, watchlist: list,
                                     entries_snapshot=None,
                                     profile=None) -> list:
    """
    Get ALL watchlist entries with their detection status from Kraken2 data.

    Unlike filter_detected_species, this returns ALL watchlist entries
    regardless of detection status. Undetected entries have reads=0.

    This provides complete visibility into what's being monitored.

    ``entries_snapshot`` (the watchlist-entries-snapshot Store) stands in for
    the manager when its singleton is empty, as it is in a background worker.
    ``profile`` is the database's flags (``loaded_database_flags``); None
    reads this process's loaded profile. A background worker holds no taxid
    mapping collection, so its caller passes the main process's flags.
    """
    # Get WatchlistManager and active entries
    manager = get_watchlist_manager()
    active_entries = manager.get_active_entries()
    if not active_entries and entries_snapshot:
        active_entries = _entries_from_snapshot(entries_snapshot)

    if not active_entries and not watchlist:
        return []

    # Get taxid mapping collection for proper db_taxid -> ncbi_taxid lookup
    from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
    mapping_collection = get_mapping_collection()

    # NCBI taxid -> Kraken2 db_taxid. Keyed by the watchlist entry, so
    # several entries sharing one database node each keep their own row --
    # that is why this direction is built rather than inverting the shared
    # index, which is many-to-one.
    ncbi_to_db = {}
    if mapping_collection:
        for ncbi_taxid, mapping in mapping_collection.mappings.items():
            if mapping.db_taxid:
                ncbi_to_db[ncbi_taxid] = mapping.db_taxid
    for key, entry in active_entries.items():
        db_taxid = getattr(entry, "db_taxid", None)
        if db_taxid:
            ncbi_to_db[key] = int(db_taxid)

    # And the reverse, for the kraken_lookup alias below. Many-to-one, so
    # the shared index supplies the primary claimant for each node.
    db_to_ncbi = {
        node: keys[0]
        for node, keys in WatchlistManager._build_db_taxid_index(
            active_entries, mapping_collection
        ).items()
    }

    # Prepare kraken data for matching (if available)
    # Two lookups: taxid-keyed and name-keyed. The name-keyed path
    # exists so a watchlist entry that does not match by taxid (because
    # the kraken DB renamed / reclassified the species) can still be
    # found via species name -- matching the matching strategy used by
    # filter_detected_species. Without this the badge count and the
    # Detected/Not-Detected card split disagree, and "5 detected"
    # entries silently collapse into the Not Detected section.
    # ``kraken_lookup`` is keyed by the report's own taxid (a database
    # taxid); ``alias_lookup`` by the watchlist key a database node was
    # mapped to. A report taxid is an NCBI taxid only on a database whose
    # profile says so (``trust_raw``): on a GTDB database row 1392 is not
    # B. anthracis, and its card read DETECTED with that row's reads.
    kraken_lookup = {}
    alias_lookup = {}
    name_lookup = {}
    named_rows = []
    trust_raw, gtdb_on = profile_flags(profile)
    if kraken_df is not None and not kraken_df.empty:
        kraken_df = kraken_df.copy()
        kraken_df['taxid_int'] = kraken_df['taxid'].fillna(0).astype(int)
        # cumul_reads is the F1-audit canonical "actually detected"
        # signal; ``reads`` collapses to zero when every read is parked
        # at root rank (the degenerate single-batch case caught by the
        # 2026-05-09 F1 fix). Use cumul_reads so the count survives.
        cumul_col = 'cumul_reads' if 'cumul_reads' in kraken_df.columns else 'reads'

        # Build lookup vectorized (avoid iterrows for performance with large dataframes)
        valid_mask = kraken_df['taxid_int'] > 0
        for taxid, reads, abundance, name in zip(
            kraken_df.loc[valid_mask, 'taxid_int'],
            kraken_df.loc[valid_mask, cumul_col].fillna(0).astype(int),
            kraken_df.loc[valid_mask, '%'].fillna(0.0).astype(float),
            kraken_df.loc[valid_mask, 'name'].fillna(''),
        ):
            entry = {'reads': int(reads), 'abundance': float(abundance),
                     'name': name, 'taxid': int(taxid)}
            named_rows.append((name, entry))
            kraken_lookup[int(taxid)] = entry
            # Also store by mapped NCBI taxid if different
            ncbi_taxid = db_to_ncbi.get(int(taxid), int(taxid))
            if ncbi_taxid != int(taxid):
                alias_lookup[ncbi_taxid] = entry
            # Index by species name too. Lowercase + strip mirrors the
            # case-insensitive comparison filter_detected_species does.
            name_key = str(name).strip().lower()
            if name_key:
                name_lookup[name_key] = entry

    # 4b. The entry's name and alternative names (``names_alt``) in the
    #    verdict matcher's normalised form ("Candidozyma auris" for the
    #    entry "Candida auris"; "Candida_auris" for "Candida auris"). The
    #    verdict's exact tier outranks its alternative-name tier, so a row
    #    whose form is an active entry's own name is that entry's, the
    #    entry listed first where several share it (the verdict's tie
    #    rule). Without this step the card read NOT DETECTED beside a
    #    verdict that matched the row by an alternative name.
    exact_owner = {}
    for key, e in active_entries.items():
        exact_owner.setdefault(_normalised_name(e.name), key)
    alt_rows = {"lookup": None}

    def by_normalised_name(entry_id, entry):
        own = _normalised_name(entry.name)
        forms = {own} | {_normalised_name(a)
                         for a in (getattr(entry, "names_alt", None) or ())}
        forms = {f for f in forms
                 if f and exact_owner.get(f, entry_id) == entry_id}
        if not forms or not named_rows:
            return None
        if alt_rows["lookup"] is None:
            lookup = {}
            for name, detection in named_rows:
                form = _normalised_name(name)
                held = lookup.get(form)
                if form and (held is None
                             or detection['reads'] > held['reads']):
                    lookup[form] = detection
            alt_rows["lookup"] = lookup
        hits = [alt_rows["lookup"][f] for f in forms
                if f in alt_rows["lookup"]]
        return max(hits, key=lambda d: d['reads']) if hits else None

    # 5. A GTDB genus-suffix form of the entry's name ("Bacillus_A
    #    anthracis" for "Bacillus anthracis"), when the verdict's entry index
    #    generates them (GTDB, or no profile loaded). An exact name wins.
    #    Without it a watched B. anthracis read NOT DETECTED beside 600 reads
    #    of its grafted GTDB node under an ACTION REQUIRED verdict. The row
    #    variants are built once, and only when a name falls through.
    gtdb_bridge = {"on": gtdb_on, "lookup": None}

    def by_gtdb_form(name):
        if not gtdb_bridge["on"]:
            return None
        if gtdb_bridge["lookup"] is None:
            gtdb_bridge["lookup"] = _row_variant_lookup(named_rows)
        return _gtdb_variant_detection(name, gtdb_bridge["lookup"])

    # Build result list from ALL active watchlist entries. One row per
    # ENTRY: active_entries is keyed by the manager's identity key, which
    # separates entries sharing an NCBI taxid but naming different database
    # nodes (E. coli / E. coli_E / E. coli_F all carry 562). Deduplicating on
    # the NCBI taxid here kept one of them and dropped the rest.
    result = []
    seen_taxids = set()
    entries_per_taxid = {}
    for entry in active_entries.values():
        entries_per_taxid[entry.taxid] = entries_per_taxid.get(entry.taxid, 0) + 1

    for entry_id, entry in active_entries.items():
        seen_taxids.add(entry.taxid)

        # Try to find detection in Kraken2 data
        # 1. The entry's own database node, when it names one
        # 2. The NCBI taxid directly, unless several entries share it (the
        #    shared taxid resolves to ONE of their nodes, so a variant would
        #    borrow a sibling's reads): through a mapped node, or as a raw
        #    report taxid on an NCBI database only
        # 3. The mapped Kraken2 db_taxid
        # 4. Species name (fallback; matches the matching strategy used by
        #    filter_detected_species so the badge count and the
        #    cards-render path agree).
        detection = None
        own_db_taxid = ncbi_to_db.get(entry_id)
        shared_taxid = entries_per_taxid.get(entry.taxid, 0) > 1

        mapped_db_taxid = ncbi_to_db.get(entry.taxid)
        if own_db_taxid and own_db_taxid in kraken_lookup:
            detection = kraken_lookup[own_db_taxid]
        elif not shared_taxid and entry.taxid in alias_lookup:
            detection = alias_lookup[entry.taxid]
        elif not shared_taxid and trust_raw and entry.taxid in kraken_lookup:
            detection = kraken_lookup[entry.taxid]
        elif not shared_taxid and mapped_db_taxid in kraken_lookup:
            detection = kraken_lookup[mapped_db_taxid]
        else:
            name_key = (entry.name or '').strip().lower()
            if name_key and name_key in name_lookup:
                detection = name_lookup[name_key]
            else:
                detection = (by_normalised_name(entry_id, entry)
                             or by_gtdb_form(entry.name))

        counted = _counted_taxid(detection)
        result.append({
            'taxid': _shown_taxid(counted, own_db_taxid or mapped_db_taxid,
                                  entry.taxid, trust_raw),
            'counted_taxid': counted,
            'entry_key': entry_id if isinstance(entry_id, int) else None,
            'ncbi_taxid': entry.taxid,
            'name': entry.name,
            'reads': detection['reads'] if detection else 0,
            'abundance': detection['abundance'] if detection else 0.0,
            'detected': counted is not None,
            'category': entry.category,
            'threat_level': entry.threat_level.value if entry.threat_level else 'unknown',
            'organism_type': entry.organism_type,
            'annotation': entry.annotation or ''
        })

    # Also include legacy watchlist entries not in WatchlistManager.
    # When the GUI runs update_main_results in the background-callback
    # worker process (audit item #3), the WatchlistManager singleton is
    # empty and this loop is the ONLY path that hydrates entries from
    # the dcc.Store-passed watchlist arg. The name fallback below
    # mirrors filter_detected_species so badge and cards agree.
    for s in watchlist:
        taxid = s.get("taxid")
        if taxid and taxid not in seen_taxids:
            seen_taxids.add(taxid)
            detection = (
                alias_lookup.get(taxid)
                or (kraken_lookup.get(taxid) if trust_raw else None)
                or kraken_lookup.get(ncbi_to_db.get(taxid))
                or name_lookup.get((s.get("name") or '').strip().lower())
                or by_gtdb_form(s.get("name"))
            )

            counted = _counted_taxid(detection)
            result.append({
                'taxid': _shown_taxid(counted, ncbi_to_db.get(taxid), taxid,
                                      trust_raw),
                'counted_taxid': counted,
                'entry_key': None,
                'ncbi_taxid': taxid,
                'name': s.get("name", "Unknown"),
                'reads': detection['reads'] if detection else 0,
                'abundance': detection['abundance'] if detection else 0.0,
                'detected': counted is not None,
                'category': 'custom',
                'threat_level': 'unknown',
                'organism_type': s.get('organism_type'),
                'annotation': s.get('annotation', '')
            })

    # Sort by: detected first (desc), then by reads (desc), then by name
    result.sort(key=lambda x: (-int(x['detected']), -x['reads'], x['name'].lower()))

    return result


def build_organism_export(table_data: list, export_format: str, filename: str = "",
                          total_reads=None, sample=None) -> dict:
    """Build the dcc.Download payload for an organism-table export.

    Pure given the table rows + format. Returns a dict with ``content`` /
    ``filename`` (+ ``type`` or ``base64``). ``xlsx`` falls back to CSV when
    openpyxl is unavailable; an unknown format also falls back to CSV.
    """
    if not filename:
        filename = "organism_results"

    df = pd.DataFrame(table_data)

    if export_format == "csv":
        return {
            "content": df.to_csv(index=False),
            "filename": f"{filename}.csv",
            "type": "text/csv",
        }
    elif export_format == "xlsx":
        # For Excel, try to use openpyxl, fall back to CSV if not available
        try:
            import io
            import openpyxl  # noqa: F401  (availability check)
            buffer = io.BytesIO()
            df.to_excel(buffer, index=False, engine='openpyxl')
            buffer.seek(0)
            import base64
            return {
                "content": base64.b64encode(buffer.getvalue()).decode(),
                "filename": f"{filename}.xlsx",
                "base64": True,
            }
        except ImportError:
            logging.warning("openpyxl not installed, falling back to CSV export")
            return {
                "content": df.to_csv(index=False),
                "filename": f"{filename}.csv",
                "type": "text/csv",
            }
    elif export_format == "txt":
        # Generate a formatted text report
        from datetime import datetime

        report_lines = [
            "=" * 60,
            "           ORGANISM ANALYSIS REPORT",
            "=" * 60,
            "",
            f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"  Sample: {sample or 'All Samples'}",
            # Rows across ranks: a genus row already contains its species,
            # so neither the row count nor the summed reads is a total.
            f"  Rows listed: {len(df)}",
            ("  Total DNA Sequences: "
             + (f"{int(total_reads):,}" if total_reads else "not available")),
            "",
            "-" * 60,
            "  TOP ORGANISMS BY ABUNDANCE",
            "-" * 60,
            "",
        ]

        # Table header
        report_lines.append(f"  {'Rank':<6} {'Organism Name':<35} {'Reads':>10} {'%':>8}")
        report_lines.append("  " + "-" * 56)

        # Vectorized report line building
        rank_map = {'S': 'Sp.', 'G': 'Gen.', 'F': 'Fam.', 'O': 'Ord.', 'C': 'Cls.', 'P': 'Phy.', 'D': 'Dom.'}
        ranks = df['rank'].map(lambda r: rank_map.get(r, r)).tolist()
        names = df['name'].apply(lambda n: n[:33] + '..' if len(n) > 35 else n).tolist()
        reads_vals = df['reads'].tolist()
        abundances = df['abundance'].tolist()

        for rank_display, name, reads_val, abundance in zip(ranks, names, reads_vals, abundances):
            report_lines.append(
                f"  {rank_display:<6} {name:<35} {reads_val:>10,} {abundance:>7.1f}%"
            )

        report_lines.extend([
            "",
            "-" * 60,
            "",
            "  NOTES:",
            "  - Sp. = Species, Gen. = Genus, Fam. = Family",
            "  - Reads = Number of DNA sequences classified",
            "  - % = share of all reads in the sample (a rank's reads include",
            "    those of the ranks below it)",
            "",
            "=" * 60,
            "                    END OF REPORT",
            "=" * 60,
        ])

        report_content = "\n".join(report_lines)

        return {
            "content": report_content,
            "filename": f"{filename}_report.txt",
            "type": "text/plain",
        }
    else:
        # Fallback to CSV
        return {
            "content": df.to_csv(index=False),
            "filename": f"{filename}.csv",
            "type": "text/csv",
        }


def create_species_alert_banner(detected_species: list) -> html.Div:
    """Create an alert banner for detected watched species."""
    if not detected_species:
        return None

    species_names = [s["name"] for s in detected_species[:5]]
    count = len(detected_species)

    # "Detected" here means any reads on a watchlist species at species
    # rank, regardless of per-pathogen alert_threshold. The Dashboard
    # verdict banner counts only entries above threshold, so the two
    # numbers can legitimately differ -- the footnote spells that out.
    head = (
        f"{count} watched species with reads"
        if count != 1
        else "1 watched species with reads"
    )
    if count <= 5:
        body = ", ".join(species_names)
    else:
        body = f"{', '.join(species_names)} (+{count - 5} more)"

    return dbc.Alert([
        html.I(className="bi bi-exclamation-triangle-fill me-2"),
        html.Strong(f"{head}: "),
        body,
        html.Br(),
        html.Small(
            "Lists every watchlist hit at species rank. The Dashboard "
            "banner counts only pathogens above their alert threshold.",
            className="text-muted",
        ),
    ], color="warning", className="mb-3")


def not_detected_caveat(
    total_reads,
    n_not_detected: int,
    low_read_floor: int = DEFAULT_LOW_READ_FLOOR,
):
    """Why this panel's "Not Detected" list is not yet a negative result.

    Returns the caveat text, or None when the negative has been earned.

    The Dashboard banner already gates on depth (select_verdict ->
    INSUFFICIENT_READS): below the floor, an absence measured over almost no
    reads is not evidence of absence. The Organisms panel split purely on
    ``detected`` and inherited none of that, so a one-read run rendered
    "Not Detected (35)" identically to a properly-powered negative -- and this
    panel is read, screenshotted and exported on its own, without the banner.

    ``total_reads=None`` means the depth could not be determined and is
    deliberately not treated as zero; that would put a false shallow-depth
    warning on every caller that cannot compute a total.
    """
    if not n_not_detected:
        return None
    if total_reads is None or total_reads >= low_read_floor:
        return None
    return (
        f"Only {total_reads:,} read{'s' if total_reads != 1 else ''} analysed "
        f"- too few to rule these organisms out. Screening is inconclusive "
        f"at this depth, not negative."
    )


def resolve_min_abundance(value, default=0.1):
    """The Organisms filter's minimum abundance (%), from the input box.

    Only an empty box falls back to the default: ``value or 0.1`` turned a
    typed 0 into 0.1, so the filter could not be switched off. Negative
    values clamp to 0.
    """
    if value is None or value == "":
        return float(default)
    try:
        return max(float(value), 0.0)
    except (TypeError, ValueError):
        return float(default)
