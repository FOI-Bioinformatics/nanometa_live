"""The operator's override of a database's taxonomy profile, saved or
cleared and pushed to every live consumer (G6).

One definition for Dash's override editor and the ``/v2`` route
``PUT``/``DELETE /preparation/profile-override``. Call it in the main
process: the singletons it updates are this process's.

This module imports no Dash, no pydantic and no ``api/`` module.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from nanometa_live.core.taxonomy.database_profile import (
    DatabaseProfile, Nomenclature)

logger = logging.getLogger(__name__)

#: dash: app/tabs/preparation_tab.py (handle_profile_override)
NO_DATABASE_SENTENCE = "Set a Kraken2 database path in Configuration first."


def refresh_live_profile(kraken_db: str, db_hash: str,
                         mappings_dir: Path) -> DatabaseProfile:
    """Recompute the effective profile after an override save/clear and push
    it to every live consumer.

    Rebuilds from the DETECTED profile on disk (never from the singleton,
    whose profile may already be a previous override) and updates: the
    matching index singleton (strategy gating / GTDB variants), the mapping
    collection singleton (what ``check_organisms`` reads for the taxid
    shortcut), and the on-disk ``{db_hash}_mappings.json`` copy so background
    workers that load it standalone see the same profile.
    ``load_profile_for_db`` consumers (Verify Taxonomy IDs, genome kingdom
    hint) read the override file from disk on every call and need no push.
    """
    from nanometa_live.core.taxonomy.database_profile import (
        apply_override, load_detected_profile,
    )
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_cache_path, get_mapping_collection, get_taxid_mapper,
        set_database_index, set_mapping_collection,
    )

    new_profile = apply_override(
        load_detected_profile(kraken_db), db_hash, mappings_dir)

    mapper = get_taxid_mapper()
    if mapper._index is not None:
        mapper._index.profile = new_profile
        set_database_index(mapper._index)

    collection = get_mapping_collection()
    if collection is not None:
        collection.profile = new_profile
        set_mapping_collection(collection)
        try:
            collection.save(str(get_mapping_cache_path(kraken_db)))
        except OSError as exc:
            logger.warning(
                "Could not persist profile onto the mappings cache: %s", exc)

    return new_profile


def change_profile_override(kraken_db: str,
                            override: Optional[DatabaseProfile]):
    """Save ``override`` for ``kraken_db`` (None clears it) and push the
    effective profile to the live consumers.

    Returns ``(profile, sentence)``: the effective profile and Dash's
    sentence; ``(None, NO_DATABASE_SENTENCE)`` when no database is
    configured (nothing is changed)."""
    from nanometa_live.core.taxonomy.database_profile import (
        clear_override, save_override)
    from nanometa_live.core.taxonomy.taxid_mapping import get_database_hash
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    # Guard the empty path explicitly: Path("") is ".", which exists, so
    # get_database_hash("") silently hashes the working directory.
    db_hash = get_database_hash(kraken_db) if kraken_db else ""
    if not db_hash:
        return None, NO_DATABASE_SENTENCE
    mappings_dir = Path(get_mappings_dir_from_env())
    if override is not None:
        save_override(db_hash, mappings_dir, override)
    else:
        clear_override(db_hash, mappings_dir)
    profile = refresh_live_profile(kraken_db, db_hash, mappings_dir)
    if override is not None:
        return profile, f"Override applied: {profile.display_label}."
    return profile, (f"Override cleared -- detection says: "
                     f"{profile.display_label}.")


def override_profile(taxids_are_ncbi: bool, nomenclature: str) -> DatabaseProfile:
    """The override the editor's two values describe (an unknown
    nomenclature is ``unknown``)."""
    try:
        chosen = Nomenclature(nomenclature or "unknown")
    except ValueError:
        chosen = Nomenclature.UNKNOWN
    return DatabaseProfile(taxids_are_ncbi=bool(taxids_are_ncbi),
                           nomenclature=chosen)
