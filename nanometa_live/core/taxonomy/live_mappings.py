"""The process's live taxid mappings, and how it follows a preparation.

Dash and the API both read the process-wide mapping collection. A scan or a
preparation run writes the mapping file in a worker process, so the
collection follows the FILE (``load_live_mappings``); ``after_preparation``
is what a main-process caller runs when a preparation action has ended.
This module imports no Dash, no pydantic and no ``api/`` module.
"""

import logging
import os
import threading
from typing import Any, Dict, Mapping, Optional, Tuple

# What the process's taxid mapping collection was last loaded from: the
# database, the mappings folder, the database hash and the stamps of the
# mapping file and the profile override file (``_mappings_key``). Scan
# Database, Run Preparation and "Regenerate mappings" write the mapping file
# in a background worker (another process), so the collection follows the
# FILE: keyed on the database path alone, a scan reached detection, Start
# and the exports only after a restart or a database switch.
_loaded_mappings_key: Optional[tuple] = None
# kraken_db -> (stamp of the file the hash reads, hash): get_database_hash
# reads 64 kB of hash.k2d, which a polling tick must not repeat.
_db_hash_memo: Dict[str, Tuple[Any, str]] = {}


def forget_loaded_mappings() -> None:
    """Make the next polling tick load the configured database's taxid
    mappings again. Called after a bundle import copied mappings into this
    session's project."""
    global _loaded_mappings_key
    _loaded_mappings_key = None


def _stamp(path) -> Optional[tuple]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns)


def _database_hash(kraken_db: str) -> str:
    from pathlib import Path

    from nanometa_live.core.taxonomy.taxid_mapping import get_database_hash

    stamp = _stamp(Path(kraken_db) / "hash.k2d") or _stamp(kraken_db)
    held = _db_hash_memo.get(kraken_db)
    if held is not None and held[0] == stamp:
        return held[1]
    digest = get_database_hash(kraken_db)
    _db_hash_memo[kraken_db] = (stamp, digest)
    return digest


def database_hash(kraken_db: str) -> str:
    """The database's hash (``get_database_hash``), read again only when
    ``hash.k2d`` changed: a page polled every few seconds must not read
    64 kB of it each time."""
    return _database_hash(kraken_db)


def _mappings_key(kraken_db: str) -> tuple:
    from pathlib import Path

    from nanometa_live.core.taxonomy.database_profile import override_path
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    db_hash = _database_hash(kraken_db)
    folder = Path(get_mappings_dir_from_env())
    return (kraken_db, str(folder), db_hash,
            _stamp(folder / f"{db_hash}_mappings.json"),
            _stamp(override_path(db_hash, folder)))


#: One load at a time: Dash serves requests from many threads, and a load
#: that recorded its key and then finished after a newer one would leave the
#: older collection live for good.
_load_lock = threading.Lock()

#: The Store payloads of "no mappings": the collection was cleared.
NO_MAPPINGS = (None, None, None)


def load_live_mappings(kraken_db: str, prior_info: Optional[dict] = None):
    """Make the process's taxid mapping collection the one in
    ``kraken_db``'s mapping file, when the mapping file or the profile
    override changed since the last load. A quiet call is four filesystem
    calls (the database folder by the callers, ``hash.k2d``, the mapping
    file and the override file).

    Returns the three Store payloads (slim collection, database info, scan
    time) after a change, else None. A database without a mapping file (a
    deleted file, or a switch to a database not scanned yet) clears the
    collection and returns ``NO_MAPPINGS``: another database's mappings and
    profile (``taxids_are_ncbi``) must not stay live. ``prior_info`` is the
    tab's ``taxmap-database-info``: its scan statistics and coverage are
    carried over for the same database, because this load cannot recompute
    them (``build_db_info``).
    """
    with _load_lock:
        return _load_live_mappings_locked(kraken_db, prior_info)


def _load_live_mappings_locked(kraken_db: str, prior_info: Optional[dict]):
    global _loaded_mappings_key
    from pathlib import Path

    from nanometa_live.core.taxonomy.taxid_mapping import (
        TaxidMappingCollection,
        set_mapping_collection,
    )

    key = _mappings_key(kraken_db)
    if key == _loaded_mappings_key:
        return None
    _loaded_mappings_key = key
    _db, folder, db_hash, mapping_stamp, _override = key
    if mapping_stamp is None:
        set_mapping_collection(None)
        logging.info("No taxid mappings for %s; none are in use", kraken_db)
        return NO_MAPPINGS
    collection = TaxidMappingCollection.load(
        str(Path(folder) / f"{db_hash}_mappings.json"))
    if not collection:
        # Unreadable (a write in progress, a damaged file): keep what is in
        # use and try again when the file changes.
        return None
    # Apply the operator's profile override before the collection becomes
    # live: detection reads the collection's profile (taxids_are_ncbi), and
    # skipping the override here meant it only took effect after a Scan
    # Database in the session (2026-08-17 reaudit, G5).
    from nanometa_live.core.taxonomy.database_profile import apply_override

    if db_hash:
        collection.profile = apply_override(collection.profile, db_hash,
                                            Path(folder))
    set_mapping_collection(collection)
    logging.info(
        "Loaded taxid mappings: %s entries, %s exact, %s fuzzy",
        collection.total_entries, collection.mapped_exact,
        collection.mapped_fuzzy)
    return _store_payloads(collection, db_hash, prior_info)


def _store_payloads(collection, db_hash: str, prior_info: Optional[dict]):
    """The three Store payloads of ``collection``."""
    from nanometa_live.core.taxonomy.db_info import build_db_info
    from nanometa_live.core.taxonomy.taxid_mapping import (
        slim_mapping_store_payload)

    # Shared builder keeps this writer's key set identical to the Scan
    # Database and override-editor writers (G7); the scan's statistics and
    # coverage are carried over for the same database (the G10 panel).
    prior = prior_info if (prior_info or {}).get("hash") == db_hash else {}
    db_info = build_db_info(collection.profile,
                            db_hash=collection.database_hash or db_hash,
                            path=collection.database_path,
                            stats=(prior or {}).get("stats"),
                            coverage=(prior or {}).get("coverage"))
    return (slim_mapping_store_payload(collection.to_dict()), db_info,
            collection.updated_at.isoformat())


def live_store_payloads(kraken_db: str, prior_info: Optional[dict] = None):
    """The three Store payloads of the collection in use, for a tab whose
    Stores were not filled by the load that made it live.

    ``load_live_mappings`` answers only the call that found the file
    changed; the collection is process-wide, so when a ``/v2`` job, another
    tab or a preparation follower loaded it, this tab's polling tick finds
    nothing changed and its Stores keep the earlier mappings. Returns None
    when the collection in use was not loaded for ``kraken_db`` (or could
    not be read), ``NO_MAPPINGS`` when that database has no mapping file.
    Reads no file.
    """
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_collection)

    with _load_lock:
        key = _loaded_mappings_key
        collection = get_mapping_collection()
    if key is None or key[0] != kraken_db:
        return None
    if key[3] is None:
        return NO_MAPPINGS
    if not collection or (collection.database_hash and key[2]
                          and collection.database_hash != key[2]):
        return None
    return _store_payloads(collection, key[2], prior_info)


def load_configured_mappings(config: Mapping[str, Any]) -> bool:
    """Load the mappings of ``config["kraken_db"]`` into the process's
    collection (``load_live_mappings``); a missing or nonexistent database
    is skipped. Never raises; a failure is logged.

    Returns True when the collection was changed. The API server calls it
    at start and after every configuration change: until then only Dash's
    polling tick loaded the mappings, so a session used through ``/v2``
    alone read "No database scanned" after a restart and launched with
    raw NCBI taxids (Phase 5 rehearsal, 2026-12-13).
    """
    try:
        kraken_db = (config or {}).get("kraken_db")
        if isinstance(kraken_db, str) and kraken_db and os.path.isdir(kraken_db):
            return load_live_mappings(kraken_db) is not None
    except Exception as exc:
        logging.warning("Live mappings were not refreshed: %s", type(exc).__name__)
    return False


def after_preparation(config: Mapping[str, Any]) -> None:
    """Make this process follow a finished preparation action.

    Loads the mappings of ``config["kraken_db"]`` (a missing or nonexistent
    database is skipped) and re-reads the genome manager's metadata when the
    process holds a manager of the configured folder. Call it in the main
    process. Never raises; a failure is logged. Returns None.
    """
    load_configured_mappings(config)
    try:
        from pathlib import Path

        from nanometa_live.core.utils import genome_manager as gm

        cfg = config or {}
        cache_dir = cfg.get("genome_cache_dir")
        if not cache_dir:
            from nanometa_live.core.utils.paths import NanometaPaths

            cache_dir = str(NanometaPaths.from_config(dict(cfg)).data_dir)
        # Only the held manager of this folder is re-read. Building one here
        # (a scan, makeblastdb for every genome without a database) would run
        # in the caller's thread, a Dash callback's included; a manager built
        # later reads the file itself.
        held = gm._genome_manager
        wanted = Path(os.path.expanduser(str(cache_dir))).resolve()
        if held is not None and Path(held.cache_dir) == wanted:
            held.reload_metadata()
    except Exception as exc:
        logging.warning("Genome list was not refreshed: %s", type(exc).__name__)
