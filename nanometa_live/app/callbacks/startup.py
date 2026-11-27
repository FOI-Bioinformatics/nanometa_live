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
from nanometa_live.app.tabs.config_tab_helpers import RUNNING_RUN_PATH_KEYS
from nanometa_live.app.utils.debounce import (
    should_skip_update, get_trigger_type,
    interval_render_is_redundant, mark_rendered,
)
from nanometa_live.app.app import background_callback_manager

# Tracks the kraken_db path the taxid mapping callback last initialised
# from. When the operator points the dashboard at a different Kraken2
# database mid-session, this lets the callback re-load mappings instead
# of being permanently gated by a boolean flag in the config dict.
_taxid_mapping_db_path: Optional[str] = None


def register_startup(app, backend_manager):

    # ========================================================================
    # Internet Auto-Detection (startup suggestion)
    # ========================================================================

    _internet_check_lock = threading.Lock()
    _internet_checked = {"done": False}
    _path_check_lock = threading.Lock()
    _paths_checked = {"done": False}

    @app.callback(
        [
            Output("app-config", "data", allow_duplicate=True),
            Output("config-reseeded", "data"),
        ],
        Input("update-interval", "n_intervals"),
        [
            State("app-config", "data"),
            State("config-reseeded", "data"),
        ],
        prevent_initial_call="initial_duplicate",
    )
    def reseed_config_after_refresh(_n, config, already_reseeded):
        """Restore the applied config after a browser refresh (round 3).

        The app-config Store is memory-scoped: a refresh mid-run reset it
        to the boot default, and nothing re-seeded it from the live
        backend -- the header said RUNNING while the verdict banner said
        STANDBY and every tab was empty. When the backend holds an
        applied config for a run this session (running, completed or
        errored) and the browser's store has no results dir of its own,
        the applied config is restored within one tick. The
        config-reseeded memory Store re-arms on every page load and
        blocks re-seeding afterwards, so a deliberate Reset is never
        fought.
        """
        from nanometa_live.app.utils.outdir_resolution import (
            resolve_outdir_for_fingerprint,
        )

        if already_reseeded:
            raise PreventUpdate
        live = getattr(backend_manager, "config", None)
        if not live:
            raise PreventUpdate
        status = getattr(backend_manager, "status", None) or {}
        run_happened = bool(
            status.get("running")
            or status.get("completed")
            or status.get("pipeline_status") in
            ("running", "completed", "error", "stopped")
        )
        if not run_happened:
            raise PreventUpdate
        if resolve_outdir_for_fingerprint(config or {}):
            raise PreventUpdate
        if not resolve_outdir_for_fingerprint(live):
            raise PreventUpdate
        logging.info("Reseeded app-config from the live backend after a "
                     "page load")
        return dict(live), True

    @app.callback(
        Output("app-config", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        Input("tabs", "active_tab"),
        Input("run-state", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def hydrate_app_config_from_live_run(_n, _tab, _run_state, config):
        """Give a new tab the configuration the running app is actually using.

        ``app.layout`` is built once, so every new tab (or refresh) receives
        the boot-time config: no computed ``results_output_directory``, none
        of the settings applied in another tab. On the round-4 audit a fresh
        tab's collision Continue then launched with an empty outdir and the
        negative control declared twenty minutes earlier was gone (H34/H33).
        While a run exists in this app process, its config is the truth for
        a tab that has not yet received it; before any run the boot config
        stands (boot is fresh by design). Runs on the first interval tick or
        tab click after load (an allow_duplicate output cannot fire on the
        initial call); a dict compare per tick, no I/O, and no_update when
        nothing differs.

        The live config is the config the pipeline was LAUNCHED with
        (``backend_manager.config`` is assigned at Start and never by
        Apply), so it is copied wholesale only into a tab whose own results
        dir (resolved as the fingerprint resolves it) is not the run's. A
        tab whose dir is the run's has been hydrated, and every later
        difference is an Apply made in it:
        overlaying the whole live config there reverted a mid-run Apply of
        ``negative_control_samples``, ``min_reads_for_validation`` or
        ``update_interval_seconds`` within one poll, while the toast had
        just promised they take effect now (bug audit 2026-11-06, finding
        13). Such a tab gets only ``RUNNING_RUN_PATH_KEYS`` overlaid, the
        same keys ``pin_running_run_paths`` holds on Apply, so the run's
        folders still cannot drift. Updating the backend's config on Apply
        instead was rejected: ``backend_manager.config`` records what the
        pipeline is running with (the collision modal's settings diff and
        the layout-mismatch poll read it), and an Apply must not rewrite
        that.
        """
        live = getattr(backend_manager, "config", None)
        status = getattr(backend_manager, "status", None) or {}
        # A launch in flight counts as a run: the Start path assigns
        # ``backend_manager.config`` before it starts the launch thread, and
        # the raw status says "running" only when that thread has finished.
        # A tab that did not press Start otherwise showed "STANDBY - Start an
        # analysis to begin" under an ACTIVE badge until the first polling
        # tick after the launch (nine seconds, 2026-11-27); the run-state
        # Input is what brings this callback at the moment of the Start.
        launching = backend_manager.transition_in_progress() is True
        started = bool(status.get("start_time")) or launching
        if not live or not started or not isinstance(live, dict):
            return no_update
        # Hydration owns the run's folders only while the run is RUNNING.
        # ``backend_manager.config`` is the launched config and persists after
        # the run ends, so a per-tick wholesale overlay kept reverting a
        # POST-run Apply that moved the results folder for the next run: the
        # tab's new folder differs from the finished run's, so it read as a
        # fresh tab and was overwritten every tick (bug audit 2026-11-06,
        # extension of finding 13). Once the run is no longer active the
        # operator may reconfigure freely; a fresh tab opened afterwards is
        # adopted by ``reseed_config_after_refresh`` (which fires for a
        # completed/errored/stopped run too), not here.
        if not (status.get("running") or launching):
            return no_update
        config = config or {}
        live_dir = resolve_outdir_for_fingerprint(live)
        hydrated = bool(live_dir) and resolve_outdir_for_fingerprint(config) == live_dir
        if hydrated:
            overlay = {k: live[k] for k in RUNNING_RUN_PATH_KEYS if live.get(k)}
        else:
            overlay = live
        if all(config.get(k) == v for k, v in overlay.items()):
            return no_update
        merged = dict(config)
        merged.update(overlay)
        return merged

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

        # A watchlist the config names but no directory provides is the
        # same class of stale reference, with a worse failure mode: zero
        # entries load and the run screens nothing (round-4 audit, H24).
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
        Output("app-config", "data", allow_duplicate=True),
        Output("taxmap-collection", "data", allow_duplicate=True),
        Output("taxmap-database-info", "data", allow_duplicate=True),
        Output("taxmap-rescan-complete", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def initialize_taxid_mappings(_n_intervals, config):
        """
        Load cached taxid mappings on startup for proper pathogen detection.

        This callback runs once when the app-config is first set and loads
        any cached mappings for the configured Kraken2 database. This enables
        proper pathogen detection with GTDB databases where taxids differ from
        NCBI taxids, and populates the Dash stores so the Watchlist &
        Preparation tab shows correct status on first visit.
        """
        from nanometa_live.app.utils.config_manager import atomic_config_update

        global _taxid_mapping_db_path

        if not config:
            return no_update, no_update, no_update, no_update

        kraken_db = config.get("kraken_db", "")
        if not kraken_db or not os.path.exists(kraken_db):
            return no_update, no_update, no_update, no_update

        # Only initialize when the configured Kraken2 database changes.
        # Keying on the path (rather than a one-shot boolean) means the
        # callback re-loads mappings if the operator switches databases
        # mid-session.
        if _taxid_mapping_db_path == kraken_db:
            return no_update, no_update, no_update, no_update

        try:
            from nanometa_live.core.taxonomy.taxid_mapping import (
                get_mapping_cache_path,
                TaxidMappingCollection,
                set_mapping_collection,
            )

            collection_data = no_update
            db_info = no_update
            rescan_time = no_update

            # Check if cached mappings exist for this database
            cache_path = get_mapping_cache_path(kraken_db)
            if cache_path.exists():
                collection = TaxidMappingCollection.load(str(cache_path))
                if collection:
                    # Apply the operator's profile override before the
                    # collection becomes live: detection reads the
                    # collection's profile (taxids_are_ncbi), and skipping
                    # the override here meant it only took effect after a
                    # Scan Database in the session (2026-08-17 reaudit, G5).
                    from pathlib import Path as _Path

                    from nanometa_live.core.taxonomy.database_profile import (
                        apply_override,
                    )
                    from nanometa_live.core.taxonomy.taxid_mapping import (
                        get_database_hash,
                    )
                    from nanometa_live.core.utils.paths import (
                        get_mappings_dir_from_env,
                    )
                    db_hash = get_database_hash(kraken_db)
                    if db_hash:
                        collection.profile = apply_override(
                            collection.profile, db_hash,
                            _Path(get_mappings_dir_from_env()),
                        )
                    set_mapping_collection(collection)
                    logging.info(
                        f"Loaded cached taxid mappings: {collection.total_entries} entries, "
                        f"{collection.mapped_exact} exact, {collection.mapped_fuzzy} fuzzy"
                    )

                    # Populate Dash stores for Watchlist & Preparation tab
                    # display (slim store form; consumers read 5 fields)
                    from nanometa_live.core.taxonomy.taxid_mapping import (
                        slim_mapping_store_payload,
                    )
                    collection_data = slim_mapping_store_payload(
                        collection.to_dict())
                    # Shared builder keeps this writer's key set identical to
                    # the Scan Database and override-editor writers (G7).
                    from nanometa_live.app.utils.db_info import build_db_info
                    db_info = build_db_info(
                        collection.profile,
                        db_hash=collection.database_hash,
                        path=collection.database_path,
                    )
                    rescan_time = collection.updated_at.isoformat()

            # Record the db path we initialised from so the next tick
            # short-circuits unless the operator switches databases.
            _taxid_mapping_db_path = kraken_db

            # Use atomic update to properly track version
            updated_config = atomic_config_update(
                config,
                {"_taxid_mapping_initialized": True},
                source="initialize_taxid_mappings"
            )

            return updated_config, collection_data, db_info, rescan_time

        except Exception as e:
            logging.debug(f"Could not load taxid mappings: {e}")
            return no_update, no_update, no_update, no_update
