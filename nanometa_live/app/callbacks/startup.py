"""Startup callbacks: missing-path warning, internet auto-detect, taxid mappings."""

import hashlib
import json
import os
import logging
import threading
import time
from typing import Any, Dict, Optional, Tuple

import dash
from dash import ALL, Dash, Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.utils.sample_detector import get_available_samples, get_sample_file_mapping
from nanometa_live.core.utils.loader_utils import check_data_freshness
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.api.config_service import get_config_service
from nanometa_live.app.utils.config_follow import (
    held_for_tab, held_is_current, source_info)
from nanometa_live.app.utils.debounce import (
    should_skip_update, get_trigger_type,
    interval_render_is_redundant, mark_rendered,
)
from nanometa_live.app.app import background_callback_manager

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
        slim_mapping_store_payload,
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
    # Shared builder keeps this writer's key set identical to the Scan
    # Database and override-editor writers (G7); the scan's statistics and
    # coverage are carried over for the same database (the G10 panel).
    from nanometa_live.app.utils.db_info import build_db_info

    prior = prior_info if (prior_info or {}).get("hash") == db_hash else {}
    db_info = build_db_info(collection.profile,
                            db_hash=collection.database_hash or db_hash,
                            path=collection.database_path,
                            stats=(prior or {}).get("stats"),
                            coverage=(prior or {}).get("coverage"))
    return (slim_mapping_store_payload(collection.to_dict()), db_info,
            collection.updated_at.isoformat())


def _announced_now() -> bool:
    """Whether the bridge's ``config-announced`` mark is among the triggers
    of this call (``triggered_by``: with an interval tick it may not be the
    one ``ctx.triggered_id`` names)."""
    from nanometa_live.app.utils.debounce import triggered_by
    try:
        return triggered_by(dash.ctx, "config-announced")
    except Exception:
        return False


def register_startup(app, backend_manager):

    # ========================================================================
    # Internet Auto-Detection (startup suggestion)
    # ========================================================================

    _internet_check_lock = threading.Lock()
    _internet_checked = {"done": False}
    _path_check_lock = threading.Lock()
    _paths_checked = {"done": False}

    @app.callback(
        Output("app-config", "data", allow_duplicate=True),
        Output("config-version", "data", allow_duplicate=True),
        Output("saved-config-snapshot", "data", allow_duplicate=True),
        Output("config-source", "data", allow_duplicate=True),
        Output("refresh-form-trigger", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        Input("config-announced", "data"),
        State("config-version", "data"),
        State("app-config", "data"),
        State("config-source", "data"),
        State("refresh-form-trigger", "data"),
        State("backend-status", "data"),
        State("config-form-fields", "disabled"),
        prevent_initial_call="initial_duplicate",
    )
    def follow_config_service(_n, _announced, held, tab_config, tab_source,
                              refresh, status, applying=None):
        """Keep this tab's copy of the configuration on the service's.

        The tab's ``config-version`` Store says what its ``app-config`` was
        made from: the service version, whether a run was active (the
        effective configuration is the run's view during a run) and a digest
        of the copy. A polling tick compares the three with the service, the
        tab's backend-status and the copy (``held_is_current``): equal is
        the whole cost of a quiet tick, with no read of the service's
        configuration or the backend. The event-stream bridge writes the
        tab's ``config-announced`` Store on ``config.changed``
        (``sse_client.js``), which brings this callback at once; it never
        writes ``config-version``, so an edit made meanwhile is dated with
        the version the copy holds. A page load starts with no version.

        When the configuration itself differs from the copy, the dirty
        baseline of the Configuration form moves to it and the form is
        reloaded; the form's unsaved edits (``config-form-draft``) are
        overlaid as before and keep the version they were made on, so they
        read as based on an older configuration (``mark_stale_draft``) and
        their Apply is refused as stale. The source banner follows the
        service's source.

        Replaces the two hydration callbacks of the old model
        (``reseed_config_after_refresh``, ``hydrate_app_config_from_live_run``):
        a new tab, a reloaded tab and a tab whose copy another interface
        changed all read the one configuration.

        While this tab's Apply is answered (``applying``: the form's fieldset
        is disabled) nothing is done: the copy this request carries predates
        the Apply, so it would differ from the service and reload the form
        after the answer, over edits typed since (Task 9 finding A). The
        Apply's answer writes the copy and its version; a change made
        elsewhere meanwhile is followed on the next tick.
        """
        service = get_config_service()
        if service is None or applying:
            raise PreventUpdate
        status = status or {}
        current = held_is_current(held, service, tab_config, status)
        if current and not _announced_now():
            raise PreventUpdate
        config, new_held = held_for_tab(service, tab_config, status)
        tab_config = tab_config or {}
        source = source_info(service)
        differs = config != tab_config
        outputs = (
            config if config != tab_config else no_update,
            new_held if new_held != held else no_update,
            config if differs else no_update,
            source if source != tab_source else no_update,
            (not refresh) if differs else no_update,
        )
        if all(o is no_update for o in outputs):
            raise PreventUpdate
        return outputs

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        Input("app-config", "data"),
        prevent_initial_call="initial_duplicate",
    )
    def warn_about_missing_paths_on_startup(config):
        """Surface stale path values from a loaded config as a toast.

        ConfigLoader.load_config already logs WARNING entries for path
        keys that point to missing locations, but operators rarely
        watch the terminal. This callback runs once per session and
        emits a single combined toast naming any path key whose value
        is set but does not exist on disk -- typically results from a
        last-session.yaml that was written when the kraken DB lived at
        a different mount point. We deliberately do NOT clear the
        field; the operator sees the stale value in Configuration and
        can re-point or remove it. Closes DB-5.
        """
        with _path_check_lock:
            if _paths_checked["done"]:
                return no_update
            _paths_checked["done"] = True

        if not config:
            return no_update

        try:
            from nanometa_live.core.utils.path_utils import report_missing_paths
            missing = report_missing_paths(config)
        except Exception:
            return no_update

        # A watchlist switched on (in the live watchlist, plan 4d) that no
        # directory provides is the same class of stale reference, with a
        # worse failure mode: zero entries load and the run screens nothing
        # (round-4 audit, H24).
        try:
            from nanometa_live.core.watchlist.watchlist_manager import (
                unresolved_watchlist_ids,
            )
            missing_lists = unresolved_watchlist_ids(config)
        except Exception:
            missing_lists = {}

        if not missing and not missing_lists:
            return no_update

        lines = [f"- {key}: {path}" for key, path in missing.items()]
        for name, dirs in missing_lists.items():
            lines.append(
                f"- watchlist '{name}' not found (searched {', '.join(dirs)})"
            )
        return {
            "type": "warning",
            "title": "Configured paths not found",
            "message": (
                "The loaded configuration references paths that do not "
                "exist on this machine. Review them in the Configuration "
                "tab before launching:\n" + "\n".join(lines)
            ),
        }

    _orphan_check_lock = threading.Lock()
    _orphan_checked = {"done": False}

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        # The resolved results folder, not app-config: a second callback
        # with the same Output AND the same Input as
        # warn_about_missing_paths_on_startup shares its callback_map key
        # and silently replaces it.
        Input("results-dir-path", "data"),
        prevent_initial_call="initial_duplicate",
    )
    def warn_about_orphan_run_on_startup(results_dir):
        """Name a pipeline from an earlier session that is still running.

        Nextflow is started in its own session and survives a GUI crash,
        so a run can be writing the results folder with no dashboard
        attached to it. The lock file records the pipeline's PID once it
        is known (BackendManager._record_nextflow_pid); on boot this reads
        that lock for the resolved results folder and says so once, with
        the PID, so the operator neither waits for a verdict this session
        will never compute nor starts a second run into the same folder
        (which _acquire_lock now refuses anyway). Field audit 2026-10-28,
        H3. Attaching to the orphan is not offered: the manager cannot
        adopt a subprocess handle it did not create.
        """
        if not results_dir:
            return no_update
        with _orphan_check_lock:
            if _orphan_checked["done"]:
                return no_update
            _orphan_checked["done"] = True
        try:
            from nanometa_live.core.workflow.backend_manager import BackendManager
            orphan = BackendManager.read_orphan_run(str(results_dir))
        except Exception:
            return no_update
        if not orphan:
            return no_update
        return {
            "type": "warning",
            "title": "A pipeline from an earlier session is still running",
            "message": BackendManager._orphan_message(orphan),
        }

    @app.callback(
        Output("internet-check-toast", "data"),
        Input("app-config", "data"),
        background=True,
        manager=background_callback_manager,
    )
    def check_internet_on_startup(config):
        """On first load, check internet and suggest offline mode if unreachable.

        Runs in a DiskcacheManager worker so the up-to-3-second
        ``requests.get`` reachability probe never holds a Werkzeug request
        thread. Writes to the dedicated ``internet-check-toast`` store
        rather than the shared ``toast-message`` output: a background
        callback writing the initial_duplicate toast-message output crashed
        the dash-renderer at load. The relay callback below mirrors the
        result into toast-message. The module-level guard lives in the
        worker process, so the probe may run on more than one of the handful
        of startup app-config writes; that is harmless (advisory toast,
        suppressed once offline mode is on)."""
        with _internet_check_lock:
            if _internet_checked["done"]:
                return no_update
            _internet_checked["done"] = True

        if config and config.get("offline_mode"):
            return no_update
        try:
            import requests as req
            req.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi",
                timeout=3,
            ).raise_for_status()
            return no_update
        except Exception:
            return {
                "type": "warning",
                "title": "No Internet Detected",
                "message": "Consider enabling Offline Mode in Settings.",
            }

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        Input("internet-check-toast", "data"),
        prevent_initial_call=True,
    )
    def relay_internet_check_toast(toast):
        """Mirror the background internet-check result into the shared toast
        channel. Kept separate (and non-background) so the background
        callback never touches the initial_duplicate toast-message output."""
        if not toast:
            raise PreventUpdate
        return toast

    # ========================================================================
    # Taxid Mapping Initialization (for pathogen detection)
    # ========================================================================
    # This runs once on startup to load cached taxid mappings if they exist.
    # Required for proper pathogen detection with GTDB/custom Kraken2 databases.

    @app.callback(
        Output("taxmap-collection", "data", allow_duplicate=True),
        Output("taxmap-database-info", "data", allow_duplicate=True),
        Output("taxmap-rescan-complete", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        State("app-config", "data"),
        State("taxmap-database-info", "data"),
        prevent_initial_call=True,
    )
    def initialize_taxid_mappings(_n_intervals, config, db_info=None):
        """Keep the process's taxid mappings equal to the mapping file.

        Loads the configured database's mappings when they changed on disk
        (``load_live_mappings``: a new database, a scan, a preparation run
        or a regeneration in a worker, a profile override, a bundle import)
        and fills this tab's Stores; a database without mappings clears
        them. A quiet tick is four filesystem calls.
        """
        # The collection is process-wide, so it follows the configuration
        # service's database, not the one a tab's copy (which the page
        # supplies) names (round-3 review, M2); the tab's copy only when no
        # service is registered.
        service = get_config_service()
        if service is not None:
            config = service.config()
        if not config:
            return no_update, no_update, no_update

        kraken_db = config.get("kraken_db", "")
        if not kraken_db or not os.path.exists(kraken_db):
            return no_update, no_update, no_update
        try:
            payload = load_live_mappings(kraken_db, db_info)
        except Exception as e:  # noqa: BLE001 -- a tick never raises
            logging.debug(f"Could not load taxid mappings: {e}")
            return no_update, no_update, no_update
        if payload is None:
            return no_update, no_update, no_update
        return payload

    @app.callback(
        Output("taxmap-rescan-status", "title", allow_duplicate=True),
        Input("taxmap-rescan-complete", "data"),
        State("app-config", "data"),
        State("taxmap-database-info", "data"),
        prevent_initial_call=True,
    )
    def adopt_scanned_mappings(_scanned_at, tab_config=None, db_info=None):
        """Load the mappings a finished Scan Database wrote, at once.

        The scan runs in a worker process, whose collection the app does
        not share; without this the polling tick picks the file up (up to
        60 s when nothing runs). The Store also moves when the tick itself
        loaded, which then finds nothing changed.
        """
        service = get_config_service()
        config = service.config() if service is not None else tab_config
        kraken_db = (config or {}).get("kraken_db", "")
        if not kraken_db or not os.path.exists(kraken_db):
            raise PreventUpdate
        try:
            payload = load_live_mappings(kraken_db, db_info)
        except Exception as e:  # noqa: BLE001 -- stated in the log only
            logging.warning("Could not load the scanned taxid mappings: %s", e)
            raise PreventUpdate
        if payload is None:
            raise PreventUpdate
        if payload == NO_MAPPINGS:
            return "No taxid mappings are in use for this database"
        return f"Mappings in use since {time.strftime('%H:%M:%S')}"
