"""
Main results tab callbacks for Nanometa Live v2.0.

This module defines the callbacks for the main results tab, which displays
organism results with visual cards, watched species alerts, and a summary
for operator-friendly viewing.

The results callback renders from the Organisms view
(``viewmodels/organisms.py``), the object the HTTP API serialises; the
components are built in ``organisms_render.py``.

Includes on-demand BLAST validation for unexpected organisms discovered during
analysis that are not on the pre-configured watchlist.
"""

import logging
import os
from datetime import datetime
from typing import List

import dash
from dash import Dash, Input, Output, State, ctx, no_update, html
from nanometa_live.app.utils.debounce import (
    interval_tick_is_redundant_store, fp_to_store,
)
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.utils.classification_loaders import load_kraken_data
# Chart functionality moved to Taxonomy tab - no chart builders needed here
from nanometa_live.core.taxonomy import database_profile
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.watchlist.service import (
    NO_SERVICE_SENTENCE, NOT_CHANGED_TITLE, ensure_manager_loaded,
    get_watchlist_service)
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.core.workflow.on_demand_helpers import (
    _normalise_sample_filter)
from nanometa_live.core.workflow.run_lock import analysis_lock_held
from nanometa_live.core.workflow.validation_lock import (
    ValidationBusy, validation_lock)
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.callback_helpers import (
    log_callback_error,
    create_empty_alert,
    create_error_alert,
    get_classification_stats,
)


# =============================================================================
# Watchlist utility functions (pure logic; extracted to main_tab_helpers.py)
# =============================================================================
# Re-exported here so existing imports (`from ...main_tab import
# filter_detected_species`, etc.) and the callbacks below keep working while the
# logic lives in a separately unit-testable module. The Organisms view
# (viewmodels/organisms.py) is now their only caller on this tab.

from nanometa_live.app.tabs.main_tab_helpers import (  # noqa: E402
    species_in_watchlist,
    add_species_to_watchlist,
    remove_species_from_watchlist,
    filter_detected_species,  # noqa: F401  (re-exported)
    get_all_watchlist_with_detection,  # noqa: F401  (re-exported)
    build_organism_export,
    failed_parts_sentence,
    line_figures,
    outcome_line,
    render_validation_results_card,
    validation_store_entry,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.config_follow import remote_refusal, toast_message
from nanometa_live.app.utils.watchlist_follow import tab_state
from nanometa_live.app.utils.remote_gate import register_request_gate
from nanometa_live.viewmodels.configuration_fields import field_default
from nanometa_live.app.utils.on_demand_results import on_demand_results
from nanometa_live.app.callbacks.samples import _dataless_samples


# The tab renders from the Organisms view, the object the HTTP API
# serialises (viewmodels/organisms.py); organisms_render builds the
# components.
from nanometa_live.viewmodels.organisms import (  # noqa: E402
    error_organisms_view, gather_organisms)
from nanometa_live.app.tabs.organisms_render import (  # noqa: E402
    card_cols, not_detected_card_cols, render_organisms)


def _has_output(sample, available_samples, file_mapping, config) -> bool:
    """Whether ``sample`` produced output, by the rule the API's sample list
    uses (``_dataless_samples``: no files on disk, or failed in the
    manifest). The aggregate always has output; the selected sample is
    judged even when the selector's list does not hold it yet."""
    if sample is None or sample == "All Samples":
        return True
    samples = list(available_samples or ())
    if sample not in samples:
        samples.append(sample)
    return sample not in _dataless_samples(samples, file_mapping, config)


VALIDATION_DURING_RUN = "Validation is unavailable while the pipeline is running."


def _validation_unavailable_while_running():
    """Modal outputs when Validate is clicked during a live run (round-4 H10).

    Opens the modal with an explanation and hides Start: the on-demand launch
    shares the live run's Nextflow session and results folder.
    """
    return (
        True, None,
        dbc.Alert([
            html.Strong("The pipeline is running. "),
            "On-demand validation shares its Nextflow session and results "
            "folder, so it can only be started after the run ends. Wait for "
            "the run to finish, or use Stop Analysis first.",
        ], color="warning"),
        0, VALIDATION_DURING_RUN, [],
        [], {"display": "none"},
        {"display": "none"}, {"display": "none"}, {"display": "inline-block"},
    )


def _entry_key_of_row(manager, row_taxid):
    """The manager key of the entry a report row is, or None: an entry
    whose database taxid (its own, else the taxid mapping's) is the row's,
    else, on a database whose profile says taxids are NCBI's, the entry
    keyed by that taxid. Disabled entries count, so a star re-enables."""
    from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
    collection = get_mapping_collection()
    for key, entry in manager._entries.items():
        db_taxid = getattr(entry, "db_taxid", None)
        if not db_taxid and collection is not None:
            mapping = collection.mappings.get(entry.taxid)
            db_taxid = getattr(mapping, "db_taxid", None)
        if db_taxid and int(db_taxid) == row_taxid:
            return key
    if (database_profile.loaded_database_taxids_are_ncbi()
            and row_taxid in manager._entries):
        return row_taxid
    return None


def _wanted_state(button_ids, values, triggered_id):
    """The state the clicked star asks for (its ``value``, "on" or "off"),
    or None when the star carries none."""
    for ident, value in zip(button_ids or [], values or []):
        if ident == triggered_id and value in ("on", "off"):
            return value == "on"
    return None


def _not_changed(sentence):
    """A ``toast-message`` toast for a watchlist change the service refused."""
    return toast_message(NOT_CHANGED_TITLE, sentence, "warning")


def _watchlist_store_data(manager):
    """The active entries in ``main-watchlist-store``'s format."""
    return [{"name": entry.name, "taxid": entry.taxid,
             "enabled": entry.enabled}
            for entry in manager.get_active_entries().values()]


def _add_row_as_custom(service, config, selected_sample, taxid):
    """Add the report row ``taxid`` as a custom species (the star of a row
    no entry is, asking for on), named from the sample's report when it
    holds the row; returns the service's outcome."""
    # Add new custom entry to watchlist
    main_dir = resolve_outdir_for_fingerprint(config)
    species_name = f"Species (taxid: {taxid})"  # Default name

    # Try to get name from Kraken data
    try:
        kraken_df = load_kraken_data(main_dir, selected_sample)
        if not kraken_df.empty:
            match = kraken_df[kraken_df['taxid'] == taxid]
            if not match.empty:
                species_name = match.iloc[0]['name'].strip()
    except Exception as e:
        logging.warning(f"Could not load species name for taxid {taxid}: {e}")

    # Add as custom entry to WatchlistManager. The row's taxid is a
    # database taxid; it is the entry's NCBI taxid only on an NCBI
    # database, and elsewhere the entry names the row by db_taxid.
    entry_data = {
        "name": species_name,
        "threat_level": "moderate",  # Default for user-added species
        "alert_threshold": 10,
        "enabled": True,
    }
    if database_profile.loaded_database_taxids_are_ncbi():
        entry_data["taxid"] = taxid
    else:
        entry_data["db_taxid"] = taxid
    outcome = service.add_custom(entry_data)
    if outcome.ok:
        logging.info(f"Added custom watchlist entry: {species_name} (taxid: {taxid})")
    return outcome


def register_main_callbacks(app: Dash):
    """
    Register callbacks for the main results tab.

    Args:
        app: Dash application
    """

    @app.callback(
        Output("organisms-freshness-row", "children"),
        Input("sample-freshness", "data"),
        Input("available-samples", "data"),
    )
    def update_organisms_freshness_row(freshness, available_samples):
        """Render per-barcode freshness pills above the Organism table.

        The row hides when only the aggregate sample is present so the
        single-input case does not gain a meaningless single pill.
        """
        import time as _time
        from nanometa_live.app.components.freshness_pill import freshness_pill
        from nanometa_live.app.utils.freshness import age_seconds_for

        freshness = freshness or {}
        if not available_samples:
            return []
        real_samples = [s for s in available_samples if s != "All Samples"]
        if len(real_samples) < 2:
            return []
        now = _time.time()
        children = []
        for sample in real_samples:
            age = age_seconds_for(freshness.get(sample), now)
            children.append(
                html.Span(
                    [html.Span(sample, className="me-2 fw-medium"),
                     freshness_pill(sample, age, class_name="")],
                    className="d-inline-flex align-items-center px-2 py-1 border rounded",
                    style={"whiteSpace": "nowrap"},
                )
            )
        return children

    @app.callback(
        Output("main-results-due", "data"),
        [
            Input("results-fingerprint", "data"),
            Input("apply-organism-filters", "n_clicks"),
            Input("selected-sample", "data"),
            Input("main-watchlist-store", "data"),
            Input("update-interval", "n_intervals"),  # Polling backstop
        ],
        [
            State("main-results-rendered-fp", "data"),
            State("main-results-due", "data"),
        ],
        prevent_initial_call=True,
    )
    def gate_main_results(_fingerprint, _clicks, _sample, _wl, _n,
                          rendered_fp, due):
        """Main-process gate for the Organisms rebuild (round 3).

        The worker below is background=True; with update-interval as a
        direct Input, DiskcacheManager spawned a worker process on every
        tick just to evaluate the redundancy guard and PreventUpdate --
        one of the two per-tick spawns behind the soak's pipe-fd leak.
        The guard runs HERE, synchronously; the worker fires only when
        this Store bumps.
        """
        # The worker holds no taxid mapping collection, so the database's
        # profile flags travel with the request from this process; read in
        # the worker they were the no-profile default whatever database is
        # loaded, and a watched card disagreed with the verdict. A change of
        # the flags alone (mappings loaded after the first build, a Scan
        # Database, an override) is news: an idle tick that sees one
        # rebuilds, or a quiet page kept the flags it was first built with.
        flags = database_profile.loaded_database_flags()
        if (interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint)
                and flags == (due or {}).get("profile")):
            raise PreventUpdate
        return {"n": int((due or {}).get("n", 0)) + 1, "profile": flags}

    @app.callback(
        [
            Output("organism-summary-container", "children"),
            Output("organism-cards-container", "children"),
            Output("detailed-organism-table", "rowData"),
            Output("total-organisms-count", "children"),
            Output("organism-results-count", "children"),
            Output("watched-species-alert-container", "children"),
            Output("watched-organisms-section", "style"),
            Output("watched-organisms-cards", "children"),
            Output("watched-organisms-count", "children"),
            # Rendered-fingerprint memo. Must be a Store, not a module global:
            # this callback is background=True and its worker process is spawned
            # fresh per invocation, so an in-process memo is empty every time.
            Output("main-results-rendered-fp", "data"),
        ],
        Input("main-results-due", "data"),
        [
            State("results-fingerprint", "data"),
            State("apply-organism-filters", "n_clicks"),
            State("selected-sample", "data"),
            State("main-watchlist-store", "data"),
            State("top-organisms-count", "value"),
            State("min-abundance", "value"),
            State("tax-rank-filter", "value"),
            State("app-config", "data"),
            State("backend-status", "data"),
            # F1 cross-tab agreement: when the operator views the
            # aggregated "All Samples" total, take the cached value
            # produced by Dashboard's compute_overall_status_cache so
            # both tabs display the same number even when fingerprint
            # ticks fire faster than the loader's read latency (per_file
            # mode emits one fingerprint advance per chunk file).
            State("dashboard-overall-status-cache", "data"),
            State("main-results-rendered-fp", "data"),
            # The worker's WatchlistManager singleton is empty; threat
            # levels and database taxids for the watched cards come from
            # the main process through this Store.
            State("watchlist-entries-snapshot", "data"),
            # Whether the selected sample produced output: the selector's
            # lists (the mapping in its slim form, about 3 kB at 96
            # samples), read by the rule the API uses (_dataless_samples).
            State("available-samples", "data"),
            State("sample-file-mapping", "data"),
        ],
        prevent_initial_call=True,
        # Audit item #3 (docs/audit/threading-2026-05-10.md): heavy kraken
        # parse + 9-output rebuild was blocking the Werkzeug request thread
        # under the GIL. Running in a DiskcacheManager worker frees the
        # main process for concurrent dashboard interactions. The Input/
        # State design already hydrates everything via dcc.Store values
        # (watchlist comes from main-watchlist-store, not the in-process
        # singleton), so this callback is safe to isolate.
        background=True,
        manager=background_callback_manager,
    )
    def update_main_results(
        _due, _fingerprint, apply_clicks, selected_sample, watchlist_store,
        top_count, min_abundance, tax_ranks, config, status,
        overall_status_cache, rendered_fp, entries_snapshot=None,
        available_samples=None, file_mapping=None,
    ):
        """Gather the Organisms view of the selected sample and render it.

        ``gather_organisms`` decides every count, row and word (the HTTP API
        serialises the same view); ``render_organisms`` builds the nine
        display outputs from it and the filter controls' values. The tenth
        output is the rendered-fingerprint memo.
        """
        # The redundancy decision lives in the main-process GATE below
        # (round 3): this worker fires only when the gate bumped
        # main-results-due, so a quiet tick never spawns a process here.
        rendered = fp_to_store(_fingerprint)
        config = config or {}

        # Background-callback isolation: the DiskcacheManager worker is a
        # separate OS process where the WatchlistManager singleton is
        # empty (CLAUDE.md "Background callback isolation"). The view reads
        # the entries from ``entries_snapshot`` there; Dash's legacy list
        # from main-watchlist-store (populated by sync_watchlist in this
        # same file) still supplies entries the snapshot does not hold.
        watchlist = [
            {"taxid": e.get("taxid"), "name": e.get("name"),
             "db_taxid": e.get("db_taxid")}
            for e in (watchlist_store or [])
            if e.get("taxid") is not None and e.get("name")
        ]
        render = dict(
            ranks=tax_ranks, min_abundance=min_abundance, top=top_count,
            blast_validation_enabled=bool(config.get("blast_validation", False)),
            # Minimum reads for the Validate button (avoids noise); a
            # configuration without the key takes the field's default (C1).
            min_reads_for_validation=config.get(
                "min_reads_for_validation",
                field_default("min_reads_for_validation")))
        view = None
        try:
            # F1 cross-tab agreement: the aggregated view takes the total
            # the Dashboard's compute_overall_status_cache produced, so
            # both tabs show one number on the same fingerprint tick.
            view = gather_organisms(
                config=config, sample=selected_sample, watchlist=watchlist,
                entries_snapshot=entries_snapshot,
                profile=(_due or {}).get("profile"),
                has_output=_has_output(selected_sample, available_samples,
                                       file_mapping, config),
                aggregate_total_reads=(overall_status_cache or {}).get(
                    "total_reads"))
            outputs = render_organisms(view, **render)
        except Exception as e:
            logging.error("Error updating organism results: %s", e,
                          exc_info=True)
            outputs = render_organisms(error_organisms_view(
                selected_sample, str(e) or type(e).__name__, config=config,
                watched_total=view.watched_total if view else 0), **render)
        return outputs + (rendered,)

    # Sync watchlist from config to main tab store
    @app.callback(
        [
            Output("main-watchlist-store", "data"),
            Output("notification-trigger", "data", allow_duplicate=True),
        ],
        Input("app-config", "data"),
        # "initial_duplicate", not True: the store MUST be hydrated on page load.
        # With prevent_initial_call=True this only ran once something wrote
        # app-config, and on the documented visualization launch
        # (--main_dir /path/to/results, no kraken_db) nothing ever does --
        # initialize_taxid_mappings short-circuits without a database. The store
        # stayed [], so the Organisms tab showed "No Watched Organisms" for the
        # whole session while the verdict banner, which reads the singleton
        # directly in the main process, could show ACTION REQUIRED. Two surfaces
        # disagreeing about a detection, with Organisms on the reassuring side.
        # The value is required (rather than plain False) because this callback
        # has an allow_duplicate output.
        prevent_initial_call="initial_duplicate",
    )
    def sync_watchlist(config):
        """Sync watchlist entries from WatchlistManager to main tab store.

        On the failure path the store is set to the empty list (so
        downstream callbacks fail closed rather than crashing), AND a
        toast is fired so the operator sees that something went wrong.
        Without the toast, the Organisms tab and the watched-species
        alert silently look like the watchlist is empty -- exactly the
        symptom the 2026-05-02 audit followup F1 flagged.
        """
        if not config:
            return [], no_update
        try:
            manager = get_watchlist_manager()
            ensure_manager_loaded(config)
            entries = manager.get_active_entries()
            return (
                [{"name": e.name, "taxid": e.taxid} for e in entries.values()],
                no_update,
            )
        except Exception as e:
            logging.exception(
                "sync_watchlist failed; main-watchlist-store will be empty"
            )
            return [], {
                "title": "Watchlist failed to load",
                "message": (
                    "Could not read the active watchlist. The Organisms "
                    "tab and watched-species alert will look empty until "
                    "this is fixed. Check the terminal log for details. "
                    f"({type(e).__name__}: {e})"
                ),
                "color": "danger",
            }

    # Show more organisms toggle. The overflow cards are BUILT here on
    # open from the paired data store and cleared on close -- a collapsed
    # dbc.Collapse mounts its children, so shipping them eagerly cost
    # 543 kB at 129 hidden cards and 2.1 MB at 500 (round-2 audit).
    @app.callback(
        [
            Output("organism-cards-overflow", "is_open"),
            Output("organism-cards-overflow", "children"),
            Output("show-more-organisms-btn", "children"),
        ],
        Input("show-more-organisms-btn", "n_clicks"),
        State("organism-cards-overflow", "is_open"),
        State("organism-cards-overflow-data", "data"),
        prevent_initial_call=True,
    )
    def toggle_show_more_organisms(n_clicks, is_open, overflow_data):
        """Toggle visibility of overflow organism cards (built on open)."""
        if not n_clicks:
            return no_update, no_update, no_update
        new_state = not is_open
        label = "Show fewer organisms" if new_state else "Show more organisms"
        children = (dbc.Row(card_cols(overflow_data))
                    if new_state else [])
        return new_state, children, label

    # Show more watched-organism cards (detected list past the cap)
    @app.callback(
        [
            Output("watched-cards-overflow", "is_open"),
            Output("watched-cards-overflow", "children"),
            Output("show-more-watched-btn", "children"),
        ],
        Input("show-more-watched-btn", "n_clicks"),
        State("watched-cards-overflow", "is_open"),
        State("watched-cards-overflow-data", "data"),
        prevent_initial_call=True,
    )
    def toggle_show_more_watched(n_clicks, is_open, overflow_data):
        """Toggle visibility of overflow watched cards (built on open)."""
        if not n_clicks:
            return no_update, no_update, no_update
        new_state = not is_open
        label = ("Show fewer watched organisms" if new_state
                 else "Show more watched organisms")
        children = (dbc.Row(card_cols(overflow_data))
                    if new_state else [])
        return new_state, children, label

    # Export modal callbacks - open modal and pre-select format
    @app.callback(
        [
            Output("export-modal", "is_open"),
            Output("export-format-select", "value"),
        ],
        [
            Input("export-all-txt", "n_clicks"),
            Input("export-all-csv", "n_clicks"),
            Input("export-all-xlsx", "n_clicks"),
            Input("confirm-export", "n_clicks"),
            Input("cancel-export", "n_clicks"),
        ],
        [
            State("export-modal", "is_open"),
            State("export-format-select", "value"),
        ],
        prevent_initial_call=True,
    )
    def toggle_export_modal(txt_clicks, csv_clicks, xlsx_clicks, confirm_clicks, cancel_clicks, is_open, current_format):
        """Toggle the export modal and pre-select format based on button clicked."""
        if not ctx.triggered:
            return is_open, current_format

        trigger_id = ctx.triggered_id

        if trigger_id == "export-all-txt":
            return True, "txt"
        elif trigger_id == "export-all-csv":
            return True, "csv"
        elif trigger_id == "export-all-xlsx":
            return True, "xlsx"
        elif trigger_id in ["confirm-export", "cancel-export"]:
            return False, current_format

        return is_open, current_format

    @app.callback(
        Output("download-organism-data", "data"),
        Input("confirm-export", "n_clicks"),
        [
            State("export-format-select", "value"),
            State("export-filename", "value"),
            State("detailed-organism-table", "rowData"),
            State("app-config", "data"),
            State("selected-sample", "data"),
        ],
        prevent_initial_call=True,
    )
    def export_organism_data(n_clicks, export_format, filename, table_data, config,
                             selected_sample=None):
        """Export organism data to file."""
        if not n_clicks or not table_data:
            return no_update

        try:
            # The sample's own read total (classified + unclassified), as on
            # the Dashboard tile; the table cannot give one.
            total_reads = None
            main_dir = resolve_outdir_for_fingerprint(config)
            if main_dir:
                kdf = load_kraken_data(main_dir, selected_sample or "All Samples")
                if not kdf.empty:
                    c, u, _ = get_classification_stats(kdf)
                    total_reads = c + u or None
            # Export payload construction is a pure function in main_tab_helpers.
            return build_organism_export(table_data, export_format, filename,
                                         total_reads=total_reads,
                                         sample=selected_sample)

        except Exception as e:
            logging.error(f"Error exporting data: {e}")
            import traceback
            traceback.print_exc()
            # Return error message as downloadable file
            return {
                "content": f"Export failed: {str(e)}",
                "filename": "export_error.txt",
                "type": "text/plain"
            }

    # Toggle watch button on organism cards - connects to WatchlistManager
    @app.callback(
        Output("main-watchlist-store", "data", allow_duplicate=True),
        Output("toast-message", "data", allow_duplicate=True),
        # Bumped after a change, so the Watchlist tab and the worker
        # snapshot (watchlist-entries-snapshot) follow the star.
        Output("watchlist-tab-state", "data", allow_duplicate=True),
        Input({"type": "toggle-watch", "taxid": dash.ALL}, "n_clicks"),
        [
            State({"type": "toggle-watch", "taxid": dash.ALL}, "id"),
            State({"type": "toggle-watch", "taxid": dash.ALL}, "value"),
            State("main-watchlist-store", "data"),
            State("app-config", "data"),
            State("selected-sample", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_watch_species(n_clicks_list, button_ids, values, watchlist,
                             config, selected_sample):
        """Watch or stop watching the species of a report row.

        The star carries the state it asks for (``value``, the opposite of
        the one it shows), so two clicks answered before the cards are
        drawn again ask for the same state: a row is added once and stays
        watched, an entry switched off stays off (plan 4d, decision 3).
        """
        if not any(n_clicks_list) or not ctx.triggered:
            return no_update, no_update, no_update

        # Get the triggered button's taxid
        triggered_id = ctx.triggered_id
        # A card added later fires the ALL input with the other stars'
        # current clicks: act only on a real click of the triggered star.
        clicked = ctx.triggered[0].get("value")
        if not isinstance(triggered_id, dict) or not clicked:
            return no_update, no_update, no_update

        taxid = triggered_id.get("taxid")
        wanted = _wanted_state(button_ids, values, triggered_id)
        if taxid is None or wanted is None:
            return no_update, no_update, no_update

        refused = remote_refusal()
        if refused:
            return no_update, toast_message(*refused), no_update

        ensure_manager_loaded(config)
        manager = get_watchlist_manager()
        service = get_watchlist_service()
        if service is None:
            return no_update, _not_changed(NO_SERVICE_SENTENCE), no_update

        # The entry this row IS, if any: its own database node, or on an
        # NCBI database the entry's NCBI taxid. Looked up among the keys
        # whatever the database, the star of "Gtdbus otherus" (GTDB row
        # 1392) toggled B. anthracis (NCBI 1392) off.
        entry_key = _entry_key_of_row(manager, taxid)

        if entry_key is not None:
            # The entry this row is: switched to the state the star asks
            # for (a disabled entry's row shows "Watch" and asks for on).
            entry = manager._entries[entry_key]
            entry_id = service.entry_id_of(entry_key)
            if entry_id is None:
                return no_update, no_update, no_update
            outcome = service.set_entries_enabled([entry_id], wanted)
            if not outcome.ok:
                return no_update, _not_changed(outcome.sentence), no_update
            logging.info(f"Watchlist entry {entry.name} (key: {entry_key}) "
                         f"set to enabled={wanted}")
        elif not wanted:
            # A row no entry is cannot be switched off.
            return no_update, no_update, no_update
        else:
            outcome = _add_row_as_custom(service, config, selected_sample, taxid)
            if not outcome.ok:
                return no_update, _not_changed(outcome.sentence), no_update

        return (_watchlist_store_data(manager), no_update,
                tab_state(f"star-{taxid}"))

    # The star of a WATCHED card: it names its entry by the manager's key
    # and toggles that entry; it never adds one. Keyed by the card's taxid
    # (the counted row's, on a database without a mapping a database node
    # that is no entry), the star above added a "moderate" entry for the
    # grafted B. anthracis row and the verdict fell from ACTION REQUIRED
    # to MONITORING.
    @app.callback(
        Output("main-watchlist-store", "data", allow_duplicate=True),
        Output("toast-message", "data", allow_duplicate=True),
        Output("watchlist-tab-state", "data", allow_duplicate=True),
        Input({"type": "toggle-watch-entry", "key": dash.ALL}, "n_clicks"),
        [
            State({"type": "toggle-watch-entry", "key": dash.ALL}, "id"),
            State({"type": "toggle-watch-entry", "key": dash.ALL}, "value"),
            State("main-watchlist-store", "data"),
            State("app-config", "data"),
            State("selected-sample", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_watched_entry(n_clicks_list, button_ids, values, watchlist,
                             config, selected_sample):
        """Switch the watched entry whose star was clicked to the state the
        star asks for (its ``value``), never a flip of the held state."""
        triggered_id = ctx.triggered_id
        # A card added later (the not-detected list opens) fires the ALL
        # input with the other stars' current clicks: act only on a real
        # click of the triggered star.
        clicked = ctx.triggered[0].get("value") if ctx.triggered else None
        if not isinstance(triggered_id, dict) or not clicked:
            return no_update, no_update, no_update
        refused = remote_refusal()
        if refused:
            return no_update, toast_message(*refused), no_update
        manager = get_watchlist_manager()
        ensure_manager_loaded(config)
        service = get_watchlist_service()
        if service is None:
            return no_update, _not_changed(NO_SERVICE_SENTENCE), no_update
        key = triggered_id.get("key")
        entry = manager._entries.get(key)
        entry_id = service.entry_id_of(key) if entry is not None else None
        if entry_id is None:
            return no_update, no_update, no_update
        new_state = _wanted_state(button_ids, values, triggered_id)
        if new_state is None:
            return no_update, no_update, no_update
        outcome = service.set_entries_enabled([entry_id], new_state)
        if not outcome.ok:
            return no_update, _not_changed(outcome.sentence), no_update
        logging.info(f"Watchlist entry {entry.name} (key: {key}) "
                     f"set to enabled={new_state}")
        return (_watchlist_store_data(manager), no_update,
                tab_state(f"star-entry-{key}"))

    # Toggle collapse for "Not Detected" watchlist section. The cards are
    # rendered HERE, on open, from the species dicts the results callback
    # stored -- and cleared on close. Keeping ~126 pre-built cards mounted
    # inside the closed collapse froze the browser on a large watchlist.
    @app.callback(
        [
            Output("not-detected-collapse", "is_open"),
            Output("not-detected-collapse", "children"),
        ],
        Input("not-detected-collapse-btn", "n_clicks"),
        [
            State("not-detected-collapse", "is_open"),
            State("not-detected-species-store", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_not_detected_collapse(n_clicks, is_open, species_dicts):
        """Toggle the Not Detected watchlist section collapse."""
        if not n_clicks:
            return is_open, no_update
        new_is_open = not is_open
        if not new_is_open:
            return new_is_open, []
        return new_is_open, dbc.Row(not_detected_card_cols(species_dicts))

    # Note: View toggle callback removed - charts moved to Taxonomy tab

    # Operator guide modal callback
    @app.callback(
        Output("operator-guide-modal", "is_open"),
        [
            Input("view-operator-guide", "n_clicks"),
            Input("close-operator-guide", "n_clicks"),
        ],
        State("operator-guide-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_operator_guide_modal(view_clicks, close_clicks, is_open):
        """Toggle the operator guide modal."""
        from dash import ctx
        if ctx.triggered_id == "view-operator-guide":
            return True
        elif ctx.triggered_id == "close-operator-guide":
            return False
        return is_open

    # =========================================================================
    # On-Demand BLAST Validation Callbacks
    # =========================================================================

    @app.callback(
        [
            Output("on-demand-validation-results", "data"),
            Output("notification-trigger", "data", allow_duplicate=True),
        ],
        Input("update-interval", "n_intervals"),
        State("app-config", "data"),
        State("on-demand-validation-results", "data"),
        prevent_initial_call=True,
    )
    def reload_on_demand_results(n_intervals, config, existing_results):
        """Sync the on-demand validation store with what is on disk.

        On a per-file failure (malformed JSON, file-system error) we
        skip the file but record its name and surface a single warning
        toast naming the offending files. Without the toast a
        partially-corrupt on_demand_validation directory looked exactly
        like a clean empty one (audit followup F1).

        The store is re-synced on every tick rather than loaded once: the
        earlier once-only guard (``if existing_results: PreventUpdate``)
        froze run A's verdicts in the store for the rest of the session,
        surviving an Archive and an Open Results switch to a different
        run (2026-08-17 audit, finding C4). A tick with no change returns
        no_update below, so the recurring cost is one listdir plus a few
        small json loads. The directory is resolved exactly as the writer
        (run_on_demand_validation) resolves it -- the reload previously
        read ``main_dir`` while the writer wrote to
        ``results_output_directory``, so results landed where the reload
        never looked.
        """
        results_dir = resolve_outdir_for_fingerprint(config)
        if not results_dir:
            raise PreventUpdate

        od_dir = os.path.join(results_dir, "on_demand_validation")
        if not os.path.isdir(od_dir):
            if existing_results:
                # The directory the store was loaded from is gone
                # (archived, or the operator switched runs): clear it.
                return {}, no_update
            raise PreventUpdate

        # One scandir on an unchanged tick; the parse is cached per directory
        # and the comparison is with this tab's own Store.
        results, skipped_files, parsed_now = on_demand_results(od_dir)
        unchanged = results == (existing_results or {})
        if unchanged and not parsed_now:
            raise PreventUpdate

        if skipped_files:
            sample = ", ".join(skipped_files[:5])
            extra = (
                f" (and {len(skipped_files) - 5} more)"
                if len(skipped_files) > 5
                else ""
            )
            notification = {
                "title": "Some on-demand results were skipped",
                "message": (
                    f"{len(skipped_files)} validation result file(s) in "
                    f"{od_dir} could not be parsed: {sample}{extra}. "
                    "Check the terminal log for details."
                ),
                "color": "warning",
            }
        else:
            notification = no_update

        if not unchanged:
            return results, notification
        # The directory changed without changing this tab's results (for
        # example a file that could not be parsed was added): surface the
        # warning only.
        return no_update, notification

    @app.callback(
        [
            Output("on-demand-validation-modal", "is_open"),
            Output("on-demand-validation-target", "data"),
            Output("validation-target-info", "children"),
            Output("validation-progress-bar", "value"),
            Output("validation-status-text", "children"),
            Output("validation-progress-log", "children"),
            Output("validation-results-section", "children"),
            Output("validation-results-section", "style"),
            Output("start-on-demand-validation", "style"),
            Output("cancel-on-demand-validation", "style"),
            Output("close-on-demand-validation", "style"),
        ],
        [
            Input({"type": "on-demand-validate", "taxid": dash.ALL, "name": dash.ALL}, "n_clicks"),
            Input("cancel-on-demand-validation", "n_clicks"),
            Input("close-on-demand-validation", "n_clicks"),
        ],
        [
            State("on-demand-validation-modal", "is_open"),
            State("selected-sample", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
        prevent_initial_call=True,
    )
    def open_validation_modal(validate_clicks, cancel_clicks, close_clicks, is_open,
                              selected_sample, config, backend_status=None):
        """Open the on-demand validation modal when Validate button is clicked."""
        if not ctx.triggered:
            return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update

        trigger_id = ctx.triggered_id

        # Handle close/cancel
        if trigger_id in ["cancel-on-demand-validation", "close-on-demand-validation"]:
            return (
                False, None,
                dbc.Alert("Select an organism to validate", color="info"),
                0, "Ready to start validation", [],
                [], {"display": "none"},
                {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"}
            )

        # Handle validate button click
        if isinstance(trigger_id, dict) and trigger_id.get("type") == "on-demand-validate":
            # Guard against false triggers: when new organism cards are created,
            # Dash pattern-matching callbacks can fire with n_clicks=0 or None.
            # Only open the modal if a button was actually clicked.
            if validate_clicks and any(c and c > 0 for c in validate_clicks):
                pass  # Proceed with modal opening
            else:
                return (no_update,) * 11

            taxid = trigger_id.get("taxid")
            name = trigger_id.get("name", f"Taxid {taxid}")

            if not taxid:
                return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update

            # On-demand validation runs `nextflow -resume` from the SAME launch
            # and work directory as the live run, so while a pipeline is
            # active it would contend for the session lock and publish into
            # the same outdir (round-4 audit, H10). Open the modal to say so
            # rather than launching.
            if backend_status and backend_status.get("running"):
                return _validation_unavailable_while_running()

            # Get read count for this organism. cumul_reads is the figure the
            # banner and organism cards show; the per-rank `reads` column made
            # this modal disagree with them (721 against 2,924 live).
            main_dir = resolve_outdir_for_fingerprint(config)
            read_count = 0
            try:
                kraken_df = load_kraken_data(main_dir, selected_sample)
                if not kraken_df.empty:
                    match = kraken_df[kraken_df['taxid'] == taxid]
                    if not match.empty:
                        col = 'cumul_reads' if 'cumul_reads' in match.columns else 'reads'
                        read_count = int(match.iloc[0][col])
                        name = match.iloc[0]['name'].strip()
            except Exception as e:
                logging.warning(f"Could not load read count for taxid {taxid}: {e}")

            # Create target info display
            target_info = dbc.Card([
                dbc.CardBody([
                    html.H5(name, className="mb-2"),
                    html.Div([
                        dbc.Badge(f"Taxid: {taxid}", color="secondary", className="me-2"),
                        dbc.Badge(f"{read_count:,} reads", color="primary", className="me-2"),
                        dbc.Badge(f"Sample: {selected_sample or 'All'}", color="info")
                    ])
                ])
            ], className="mb-3")

            return (
                True,
                {"taxid": taxid, "name": name, "sample": selected_sample, "read_count": read_count},
                target_info,
                0, "Ready to start validation. Click 'Start Validation' to begin.", [],
                [], {"display": "none"},
                {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"}
            )

        return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update

    # Main-process gate in front of the validation worker, which serves no
    # request: a page from another computer is refused here (C14 as
    # extended on 2026-12-03; app/utils/remote_gate.py).
    register_request_gate(
        app, button="start-on-demand-validation",
        request="on-demand-validation-request",
        refusal_outputs=[Output("validation-status-text", "children",
                                allow_duplicate=True)],
        refuse_with=lambda refused: (f"{refused[0]}: {refused[1]}",),
    )

    @app.callback(
        [
            Output("validation-progress-bar", "value", allow_duplicate=True),
            Output("validation-status-text", "children", allow_duplicate=True),
            Output("validation-progress-log", "children", allow_duplicate=True),
            Output("validation-results-section", "children", allow_duplicate=True),
            Output("validation-results-section", "style", allow_duplicate=True),
            Output("start-on-demand-validation", "style", allow_duplicate=True),
            Output("cancel-on-demand-validation", "style", allow_duplicate=True),
            Output("close-on-demand-validation", "style", allow_duplicate=True),
            Output("on-demand-validation-results", "data", allow_duplicate=True),
        ],
        Input("on-demand-validation-request", "data"),
        [
            State("on-demand-validation-target", "data"),
            State("app-config", "data"),
            State("on-demand-validation-results", "data"),
            State("on-demand-method-select", "value"),
        ],
        background=True,
        manager=background_callback_manager,
        # Stream a live status line while the (minutes-long) validation runs.
        # progress targeting the same component as a regular Output is allowed
        # within one callback (see regenerate_mappings). No Python singleton is
        # mutated here -- the only state output is the results dcc.Store, which
        # crosses back to the main process fine -- so a plain background
        # callback (no separate finalize) is sufficient.
        progress=[Output("validation-status-text", "children", allow_duplicate=True)],
        running=[(Output("start-on-demand-validation", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def run_on_demand_validation(set_progress, n_clicks, target, config, existing_results, validation_method):
        """Run on-demand BLAST validation for the selected organism (background)."""
        if not n_clicks or not target:
            return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update

        taxid = target.get("taxid")
        name = target.get("name")
        sample = target.get("sample")

        if not taxid:
            return no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update, no_update

        log_entries = []

        def add_log(message: str, level: str = "info"):
            timestamp = datetime.now().strftime("%H:%M:%S")
            color_class = {
                "info": "text-info",
                "success": "text-success",
                "warning": "text-warning",
                "error": "text-danger"
            }.get(level, "text-muted")
            log_entries.append(html.Div([
                html.Span(f"[{timestamp}] ", className="text-muted"),
                html.Span(message, className=color_class)
            ]))
            return log_entries[-20:]  # Keep last 20 entries

        def refused(sentence):
            """The dialog's outputs when nothing was started: the reason, and
            Start still offered."""
            add_log(sentence, "warning")
            return (
                0, sentence,
                log_entries, [], {"display": "none"},
                {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"},
                existing_results or {}
            )

        try:
            # Get config paths
            main_dir = resolve_outdir_for_fingerprint(config)
            input_dir = config.get("nanopore_output_directory", "") if config else ""

            if not main_dir:
                add_log("Error: Results directory not configured", "error")
                return (
                    0, "Validation failed - no results directory",
                    log_entries, [], {"display": "none"},
                    {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"},
                    existing_results or {}
                )

            # Check that Kraken2 per-read output files exist before attempting validation
            kraken2_dir = os.path.join(main_dir, "kraken2")
            has_output_files = False
            if os.path.isdir(kraken2_dir):
                for f in os.listdir(kraken2_dir):
                    if ".output" in f or f.endswith(".kraken2"):
                        has_output_files = True
                        break

            if not has_output_files:
                add_log("Kraken2 per-read output files not found", "error")
                return (
                    0,
                    "Kraken2 per-read output files not found. Enable 'Save read assignments' in the configuration and re-run the pipeline.",
                    log_entries, [], {"display": "none"},
                    {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"},
                    existing_results or {}
                )

            add_log(f"Starting validation for {name} (taxid: {taxid})", "info")

            from nanometa_live.core.workflow.on_demand_validator import (
                OnDemandValidator, ValidationCancelled, ValidationFailed,
                ValidationTarget)

            # Create validator instance
            validator = OnDemandValidator(
                results_dir=main_dir,
                input_dir=input_dir if input_dir else None,
                cache_dir=(config.get("genome_cache_dir") if config else None),
            )

            def say(text):
                add_log(text)
                set_progress((text,))

            method = validation_method if validation_method in ("blast", "minimap2", "both") else "blast"
            sample = _normalise_sample_filter(sample)
            # One validation at a time per installation, whichever interface
            # started it; Start, the deletes and an import read this lock.
            # The run lock is read once this one is held: a Start that took it
            # first is seen here, and a later one sees this validation.
            with validation_lock(NanometaPaths.from_config(config or {}).data_dir,
                                 holder="dash", organism=name or f"taxid {taxid}") as held:
                if analysis_lock_held(main_dir):
                    return refused(VALIDATION_DURING_RUN)
                try:
                    outcome = validator.validate(
                        ValidationTarget(int(taxid), name or f"taxid {taxid}",
                                         method, sample=sample),
                        config or {}, held=held, cancelled=held.cancel_asked,
                        say=say)
                except ValidationCancelled:
                    return refused("The validation was cancelled.")
                except ValidationFailed as failed:
                    return refused(f"Validation failed: {failed.sentence}")

            line = outcome_line(outcome, sample)
            if line is None:
                return refused("The validation finished and gave no result "
                               f"for {outcome.name}.")
            total = "--" if line.total is None else f"{line.total:,}"
            summary = (f"Validation complete: {line.validated:,} of {total} "
                       f"reads validated in {line.sample}")
            add_log(summary, "success")
            not_checked = failed_parts_sentence(outcome)
            if not_checked:
                add_log(not_checked, "warning")
            figures = line_figures(line)
            updated_results = dict(existing_results or {})
            if figures is not None:
                updated_results[str(taxid)] = validation_store_entry(figures, taxid, name)
            return (
                100, " ".join(filter(None, (
                    "Validation complete!" if figures else summary,
                    not_checked))), log_entries,
                render_validation_results_card(figures) if figures else [],
                {"display": "block" if figures else "none"},
                {"display": "none"}, {"display": "none"}, {"display": "inline-block"},
                updated_results
            )

        except ValidationBusy as busy:
            return refused(busy.sentence)
        except ImportError as e:
            add_log(f"Import error: {e}", "error")
            return (
                0, "Validation module not available",
                log_entries, [], {"display": "none"},
                {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"},
                existing_results or {}
            )
        except Exception as e:
            logging.error(f"On-demand validation error: {e}")
            import traceback
            traceback.print_exc()
            add_log(f"Error: {str(e)}", "error")
            return (
                0, f"Error: {str(e)}",
                log_entries, [], {"display": "none"},
                {"display": "inline-block"}, {"display": "inline-block"}, {"display": "none"},
                existing_results or {}
            )
