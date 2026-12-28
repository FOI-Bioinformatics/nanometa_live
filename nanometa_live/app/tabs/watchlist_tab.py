"""
Watchlist Tab Callbacks for Nanometa Live.

Handles all callback logic for the Watchlist management tab:
- Watchlist file toggles
- Pathogens table updates
- Individual pathogen toggle/edit
- API validation (manual button)
- Add custom species with API lookup
"""

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dash import Dash, Input, Output, State, ctx, ALL, MATCH, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
from dash import html

from nanometa_live.core.watchlist.service import (
    CHANGED_SINCE_OPENED,
    FILE_NOT_REMOVED,
    FILE_NOT_REMOVED_TITLE,
    INVALID,
    NO_SERVICE_SENTENCE,
    OK,
    NOT_CHANGED_TITLE,
    ensure_manager_loaded,
    entry_values,
    get_watchlist_service,
)
from nanometa_live.core.watchlist.watchlist_manager import (
    entry_ref,
    get_watchlist_manager,
)
from nanometa_live.app.layouts.watchlist_layout import (
    _create_watchlist_pathogen_list,
    create_pathogen_row,
    create_watchlist_file_item,
    create_api_lookup_result,
    create_api_details_content,
    create_missing_genome_item,
)
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.watchlist_follow import rendered_version, tab_state
from nanometa_live.app.utils.config_follow import (
    refusal_alert, remote_refusal, toast_message)

logger = logging.getLogger(__name__)


# Rows per page in the pathogens table. Row action ids are keyed by taxid,
# so pattern-matching callbacks work regardless of which page is shown.
WATCHLIST_TABLE_PAGE_SIZE = 25

# The quick-start buttons and the built-in list each switches.
QUICK_START_LISTS = (
    ("quick-start-clinical", "clinical_pathogens"),
    ("quick-start-foodborne", "foodborne"),
    ("quick-start-water", "who_drinking_water"),
    ("quick-start-respiratory", "respiratory"),
    ("quick-start-cdc", "cdc_bioterrorism"),
    ("quick-start-who", "who_priority"),
    ("quick-start-nosocomial", "nosocomial_eskape"),
    ("quick-start-wastewater", "wastewater_surveillance"),
    ("quick-start-zoonotic", "zoonotic_one_health"),
)


def _not_changed(sentence: str) -> Dict[str, str]:
    """A ``toast-message`` toast for a refused watchlist change."""
    return toast_message(NOT_CHANGED_TITLE, sentence, "warning")


def _take_on_other_instances_changes() -> None:
    """Reload the watchlist when another instance on the project changed
    its state file (D2b; one ``stat`` when nothing changed). Called by the
    tab's table and stats renders in the app process; a process without
    the service (a background worker) has nothing to reload."""
    service = get_watchlist_service()
    if service is not None:
        service.refresh_if_changed()


def register_watchlist_callbacks(app: Dash) -> None:
    """
    Register all watchlist tab callbacks.

    Args:
        app: Dash application instance
    """
    # Sweep decoded uploads a previous session left in .pending/ (a worker
    # crash or restart between upload and finalize strands the file there).
    # Registration runs once per app boot, in the main process. Resolved via
    # the pure env resolver, NOT get_watchlist_loader(): instantiating the
    # loader singleton here freezes it to registration-time environment,
    # which leaks across tests and precedes the app's own configuration.
    try:
        from nanometa_live.core.utils.paths import get_watchlists_dir_from_env

        pending_dir = Path(get_watchlists_dir_from_env()) / ".pending"
        if pending_dir.is_dir():
            for stale in pending_dir.iterdir():
                stale.unlink(missing_ok=True)
    except Exception:
        logger.debug("Pending-upload sweep skipped", exc_info=True)

    # ---------------------------------------------------------------------
    # Following a change made elsewhere (plan 4d Task 12b; goal 4, D12)
    # ---------------------------------------------------------------------

    @app.callback(
        Output("watchlist-version-seen", "data"),
        Input("watchlist-tab-state", "data"),
        prevent_initial_call=False,
    )
    def record_watchlist_version(_tab_state):
        """The watchlist service's version as this tab's renders read it.

        Every render of the tab's watchlist (stats, quick start, files,
        table, startup note) fires on ``watchlist-tab-state``, and so does
        this: the page load, a change made in this tab and the follow below
        all record the version the renders are reading, so the follow does
        not render again a change this tab already shows. Per tab, in a
        Store, never in a module variable."""
        service = get_watchlist_service()
        return service.version if service is not None else None

    def _moved_past(service, seen, tab_state_now) -> bool:
        """Whether the service's version is neither the one this tab last
        recorded nor the one its ``watchlist-tab-state`` carries."""
        return service.version not in (seen, rendered_version(tab_state_now))

    @app.callback(
        Output("watchlist-follow-check", "disabled"),
        Output("watchlist-follow-check", "max_intervals"),
        Input("config-announced", "data"),
        Input("update-interval", "n_intervals"),
        State("watchlist-version-seen", "data"),
        State("watchlist-tab-state", "data"),
        State("watchlist-follow-check", "n_intervals"),
        prevent_initial_call=True,
    )
    def follow_watchlist_service(_announced, _tick, seen, tab_state_now, checks):
        """Notice that the watchlist changed elsewhere; the check below
        renders it.

        A change made in /v2, in another Dash tab or by another instance on
        the project moves the service's version without writing this tab's
        Stores, so an open Watchlist tab kept its quick start, files and
        table until a reload (Task 12b). ``config.changed`` (whose data
        carries the watchlist version) marks ``config-announced`` at once;
        without an event stream the polling tick picks the change up, and
        the tick also takes on another instance's write to the state file
        (``refresh_if_changed``, one ``stat`` when nothing changed). Main
        process, synchronous and cheap: an unchanged version is
        ``PreventUpdate``.

        A moved version is not rendered here but armed for one check
        ``FOLLOW_SETTLE_MS`` later (the ``watchlist-follow-check`` interval,
        one more interval than it has fired). A change made in this tab
        sends its ``config.changed`` while the change's own answer is on its
        way, and that answer renders the change and carries the version it
        produced (``app/utils/watchlist_follow.tab_state``): measured in
        Chromium, the event's request left 85 ms after the click and before
        the answer arrived, so rendering at once rendered every same-tab
        change twice (fix round 1 of Task 12). By the check, the answer has
        arrived and there is nothing to render."""
        service = get_watchlist_service()
        if service is None:
            raise PreventUpdate
        service.refresh_if_changed()
        if not _moved_past(service, seen, tab_state_now):
            raise PreventUpdate
        return False, (checks or 0) + 1

    @app.callback(
        Output("watchlist-tab-state", "data", allow_duplicate=True),
        Output("watchlist-version-seen", "data", allow_duplicate=True),
        Output("watchlist-follow-check", "disabled", allow_duplicate=True),
        Input("watchlist-follow-check", "n_intervals"),
        State("watchlist-version-seen", "data"),
        State("watchlist-tab-state", "data"),
        prevent_initial_call=True,
    )
    def render_watchlist_followed(checks, seen, tab_state_now):
        """Bump ``watchlist-tab-state`` when the service is still past what
        this tab renders, ``FOLLOW_SETTLE_MS`` after the follow noticed it.
        Every reader of the Store follows: the tab's renders, the entries
        snapshot of the background workers and the verdict banner. Measured
        in Chromium: one stats render per same-tab click
        (tests/e2e/test_v2_watchlist.py::test_a_change_made_in_the_dash_tab_is_rendered_once)
        and a change from /v2 on an open tab within about a second."""
        if not checks:
            raise PreventUpdate
        service = get_watchlist_service()
        if service is None or not _moved_past(service, seen, tab_state_now):
            return no_update, no_update, True
        version = service.version
        return tab_state(f"followed-{version}"), version, True

    # ---------------------------------------------------------------------
    # Stats Bar Update
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-stat-total", "children"),
            Output("watchlist-stat-active", "children"),
            Output("watchlist-stat-validated", "children"),
            Output("watchlist-stat-critical", "children"),
            Output("watchlist-stat-high", "children"),
            Output("watchlist-stat-moderate", "children"),
            Output("watchlist-stat-low", "children"),
        ],
        [
            Input("watchlist-tab-state", "data"),
            Input("tabs", "active_tab"),
        ],
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_stats(tab_state: Dict, active_tab: str, config: Dict) -> Tuple:
        """Update statistics displays in the stats bar."""
        manager = get_watchlist_manager()

        ensure_manager_loaded(config)
        _take_on_other_instances_changes()

        stats = manager.get_statistics()
        # Count validated against the ENABLED set so un-ticking a watchlist
        # lowers the denominator instead of leaving a stale total.
        validation_status = manager.get_validation_status(enabled_only=True)

        by_threat = stats.get("by_threat_level", {})

        return (
            str(stats.get("total_entries", 0)),
            str(stats.get("active_entries", 0)),
            str(validation_status.get("validated", 0)),
            f"Critical: {by_threat.get('critical', 0)}",
            f"High: {by_threat.get('high', 0)}",
            f"Moderate: {by_threat.get('moderate', 0)}",
            f"Low: {by_threat.get('low', 0)}",
        )

    # ---------------------------------------------------------------------
    # Quick Start Section
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("quick-start-feedback", "children"),
        ],
        [Input(button, "n_clicks") for button, _wl in QUICK_START_LISTS],
        [State(button, "outline") for button, _wl in QUICK_START_LISTS]
        + [State("watchlist-table-refresh", "data")],
        prevent_initial_call=True,
    )
    def quick_start_watchlist(*args):
        """Switch a predefined watchlist on or off with one click.

        The click asks for the state opposite to the one the button shows
        (an outlined button shows the list off), never for a flip of the
        held state: two clicks answered before the buttons are drawn again
        ask for the same state (plan 4d, decision 3).
        """
        if not ctx.triggered_id:
            raise PreventUpdate
        count = len(QUICK_START_LISTS)
        outlines = dict(zip((b for b, _wl in QUICK_START_LISTS),
                            args[count:2 * count]))
        current_refresh = args[2 * count]

        button_id = ctx.triggered_id
        wl_id = dict(QUICK_START_LISTS).get(button_id)
        if not wl_id:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return no_update, no_update, refusal_alert(refused)
        wanted = outlines.get(button_id) is not False
        title = wl_id.replace('_', ' ').title()
        service = get_watchlist_service()
        manager = get_watchlist_manager()
        before = len(manager.get_all_entries())
        outcome = (service.set_list_enabled(wl_id, wanted)
                   if service is not None else None)
        if outcome is None or not outcome.ok:
            feedback = html.Span([
                html.I(className="bi bi-exclamation-triangle text-warning me-1"),
                outcome.sentence if outcome is not None else NO_SERVICE_SENTENCE,
            ], className="text-warning")
            return no_update, no_update, feedback
        if wanted:
            pathogens = manager.get_watchlist_pathogens_preview(wl_id)
            feedback = html.Span([
                html.I(className="bi bi-check-circle text-success me-1"),
                f"Enabled {title} ({len(pathogens)} pathogens)"
            ], className="text-success")
        else:
            removed = max(0, before - len(manager.get_all_entries()))
            feedback = html.Span([
                html.I(className="bi bi-x-circle text-secondary me-1"),
                f"Disabled {title} ({removed} entries removed)"
            ], className="text-secondary")
        action = "enable" if wanted else "disable"
        return (tab_state(f"{action}-{wl_id}"),
                (current_refresh or 0) + 1, feedback)

    # ---------------------------------------------------------------------
    # Quick Start Button Styling
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("quick-start-clinical", "color"),
            Output("quick-start-clinical", "outline"),
            Output("quick-start-foodborne", "color"),
            Output("quick-start-foodborne", "outline"),
            Output("quick-start-water", "color"),
            Output("quick-start-water", "outline"),
            Output("quick-start-respiratory", "color"),
            Output("quick-start-respiratory", "outline"),
            Output("quick-start-cdc", "color"),
            Output("quick-start-cdc", "outline"),
            Output("quick-start-who", "color"),
            Output("quick-start-who", "outline"),
            Output("quick-start-nosocomial", "color"),
            Output("quick-start-nosocomial", "outline"),
            Output("quick-start-wastewater", "color"),
            Output("quick-start-wastewater", "outline"),
            Output("quick-start-zoonotic", "color"),
            Output("quick-start-zoonotic", "outline"),
        ],
        [
            Input("watchlist-tab-state", "data"),
            Input("watchlist-table-refresh", "data"),
        ],
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_quick_start_button_styles(tab_state, table_refresh, config):
        """Update quick-start button colors based on enabled watchlists."""
        manager = get_watchlist_manager()
        ensure_manager_loaded(config)

        watchlists = manager.get_available_watchlists()
        enabled_ids = {wl["id"] for wl in watchlists if wl.get("enabled")}

        # (wl_id, base_color_when_enabled)
        buttons = [
            ("clinical_pathogens", "primary"),
            ("foodborne", "warning"),
            ("who_drinking_water", "info"),
            ("respiratory", "secondary"),
            ("cdc_bioterrorism", "danger"),
            ("who_priority", "dark"),
            ("nosocomial_eskape", "danger"),
            ("wastewater_surveillance", "info"),
            ("zoonotic_one_health", "success"),
        ]

        results = []
        for wl_id, base_color in buttons:
            if wl_id in enabled_ids:
                results.extend([base_color, False])  # Solid filled button
            else:
                results.extend([base_color, True])  # Outlined in original color
        return tuple(results)

    # ---------------------------------------------------------------------
    # Watchlist Files Section
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-builtin-list", "children"),
            Output("watchlist-custom-list", "children"),
        ],
        Input("watchlist-tab-state", "data"),
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_watchlist_files(tab_state: Dict, config: Dict) -> Tuple:
        """Update the watchlist files lists with expandable items."""
        manager = get_watchlist_manager()

        ensure_manager_loaded(config)
        _take_on_other_instances_changes()

        watchlists = manager.get_available_watchlists()

        builtin = [wl for wl in watchlists if wl.get("source") == "builtin"]
        custom = [wl for wl in watchlists if wl.get("source") in ("user", "project")]

        # Sort built-in watchlists to match quick-start button order
        _BUILTIN_ORDER = [
            "clinical_pathogens",
            "foodborne",
            "who_drinking_water",
            "respiratory",
            "cdc_bioterrorism",
            "who_priority",
            "nosocomial_eskape",
            "wastewater_surveillance",
            "zoonotic_one_health",
        ]
        _order_map = {wl_id: i for i, wl_id in enumerate(_BUILTIN_ORDER)}
        builtin.sort(key=lambda wl: _order_map.get(wl.get("id", ""), 999))

        # Headers only: the per-watchlist pathogen rows render on expand
        # (toggle_watchlist_expand), not up front. Pre-rendering every
        # list's rows here cost ~4,400 components per update and a YAML
        # preview load per watchlist.
        builtin_items = [create_watchlist_file_item(wl) for wl in builtin]
        custom_items = [create_watchlist_file_item(wl) for wl in custom]

        if not builtin_items:
            builtin_items = [html.P("No built-in watchlists available.", className="text-muted")]
        if not custom_items:
            custom_items = [html.P("No custom watchlists loaded.", className="text-muted")]

        # Files that fail validation used to vanish from this list with only
        # a terminal log line -- name them so the operator knows a list they
        # placed here is not (fully) active (finding W4).
        from nanometa_live.core.watchlist.watchlist_loader import (
            get_watchlist_loader,
        )
        invalid_files = get_watchlist_loader().find_invalid_watchlist_files()
        if invalid_files:
            custom_items.insert(0, dbc.Alert(
                [
                    html.Div([
                        html.I(className="bi bi-exclamation-triangle-fill me-2"),
                        html.Strong(
                            f"{len(invalid_files)} watchlist file(s) failed "
                            f"validation and may be skipped or load "
                            f"incompletely:"
                        ),
                    ], className="mb-1"),
                    html.Ul([
                        html.Li([html.Code(name), f" — {problem}"])
                        for name, problem in invalid_files[:5]
                    ], className="mb-0 small"),
                ],
                color="warning", className="py-2",
            ))

        return builtin_items, custom_items

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        Input({"type": "watchlist-file-toggle", "index": ALL}, "value"),
        [
            State({"type": "watchlist-file-toggle", "index": ALL}, "id"),
            State("watchlist-table-refresh", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_watchlist_file(values: List[bool], ids: List[Dict], current_refresh: int) -> Tuple[Dict, int, Any]:
        """Handle watchlist file enable/disable toggles."""
        if not ctx.triggered_id:
            raise PreventUpdate

        manager = get_watchlist_manager()

        # Apply only the toggle that actually changed (ctx.triggered_id),
        # not every toggle in the group. The previous loop re-applied all n
        # enable/disable calls on every single toggle -- correct, but O(n)
        # wasted work (and any per-call side effects fired n times).
        if not isinstance(ctx.triggered_id, dict):
            raise PreventUpdate
        changed_id = ctx.triggered_id.get("index")
        changed_value = None
        for value, id_dict in zip(values, ids):
            if id_dict.get("index") == changed_id:
                changed_value = value
                break
        # Spurious-fire guard, as in toggle_nested_pathogen: Dash re-fires
        # this ALL callback when the toggles are ADDED to the layout (page
        # load, list re-render) with their current values. Without it every
        # page load "applied" the current state as an operator change.
        if changed_id and bool(changed_value) == (
                changed_id in manager.get_enabled_watchlists()):
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            # The tab state moves so the list is drawn again with the switch
            # at the state the watchlist holds; nothing else changes.
            return (tab_state(f"refused-{changed_id}"), no_update,
                    toast_message(*refused))
        if not changed_id:
            raise PreventUpdate
        service = get_watchlist_service()
        if service is None:
            return (tab_state(f"not-changed-{changed_id}"), no_update,
                    _not_changed(NO_SERVICE_SENTENCE))
        outcome = service.set_list_enabled(changed_id, bool(changed_value))
        if not outcome.ok:
            # Drawn again at the held state, with the reason.
            return (tab_state(f"not-changed-{changed_id}"), no_update,
                    _not_changed(outcome.sentence))

        # Return updated state and increment refresh counter
        new_refresh = (current_refresh or 0) + 1
        return tab_state(str(ctx.triggered_id)), new_refresh, no_update

    # ---------------------------------------------------------------------
    # Watchlist Expand/Collapse
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output({"type": "watchlist-pathogen-collapse", "index": MATCH}, "is_open"),
            Output({"type": "watchlist-expand-icon", "index": MATCH}, "style"),
            Output({"type": "watchlist-pathogen-collapse-content", "index": MATCH}, "children"),
        ],
        Input({"type": "watchlist-expand-trigger", "index": MATCH}, "n_clicks"),
        State({"type": "watchlist-pathogen-collapse", "index": MATCH}, "is_open"),
        prevent_initial_call=True,
    )
    def toggle_watchlist_expand(n_clicks: int, is_open: bool) -> Tuple[bool, Dict, Any]:
        """Toggle expand/collapse of watchlist pathogen list.

        The rows are rendered here, on open, and cleared on close: a
        collapsed dbc.Collapse still mounts its children, so embedding
        every watchlist's rows up front kept ~311 rows permanently in the
        DOM (audit 2026-08-21).
        """
        if not n_clicks:
            raise PreventUpdate

        new_is_open = not is_open

        # Rotate chevron icon
        icon_style = {
            "transition": "transform 0.2s",
            "fontSize": "16px",
            "transform": "rotate(90deg)" if new_is_open else "rotate(0deg)"
        }

        if not new_is_open:
            return new_is_open, icon_style, []

        wl_id = None
        if isinstance(ctx.triggered_id, dict):
            wl_id = ctx.triggered_id.get("index")
        if not wl_id:
            raise PreventUpdate
        pathogens = get_watchlist_manager().get_watchlist_pathogens_preview(wl_id)
        content = _create_watchlist_pathogen_list(pathogens, wl_id)
        return new_is_open, icon_style, content

    # ---------------------------------------------------------------------
    # Nested Pathogen Toggle
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        Input({"type": "watchlist-nested-pathogen-toggle", "index": ALL, "watchlist": ALL}, "value"),
        State({"type": "watchlist-nested-pathogen-toggle", "index": ALL, "watchlist": ALL}, "id"),
        prevent_initial_call=True,
    )
    def toggle_nested_pathogen(values: List[bool], ids: List[Dict]) -> Tuple[Dict, Any]:
        """Handle individual pathogen enable/disable toggles within watchlist sections."""
        if not ctx.triggered_id:
            raise PreventUpdate

        # ctx.triggered_id is already the dict ID for pattern-matching callbacks
        triggered_id = ctx.triggered_id
        if not isinstance(triggered_id, dict):
            raise PreventUpdate

        taxid = triggered_id.get("index")
        watchlist_id = triggered_id.get("watchlist")

        if taxid is None:
            raise PreventUpdate

        # Find the new value for this specific checkbox
        for value, id_info in zip(values, ids):
            if id_info.get("index") == taxid and id_info.get("watchlist") == watchlist_id:
                manager = get_watchlist_manager()
                service = get_watchlist_service()
                # Spurious-fire guard: expanding a watchlist ADDS its nested
                # checkboxes to the layout, and Dash re-fires this ALL
                # callback for newly added components with their current
                # values. Treating that as an edit bumped tab-state, which
                # re-rendered the file list and wiped the just-expanded
                # content. A value equal to the entry's current state is not
                # an operator action.
                entry = manager.get_entry_by_taxid(taxid)
                if entry is not None and bool(entry.enabled) == bool(value):
                    raise PreventUpdate
                # The manager cannot resolve this key (a row of a list that
                # is not switched on carries the NCBI taxid, which is not a
                # storage key there). Nothing would change, so writing
                # tab-state here would only feed the re-render cascade.
                if entry is None:
                    raise PreventUpdate
                refused = remote_refusal()
                if refused:
                    # Drawn again at the held state; nothing else changes.
                    return (tab_state(f"refused-{taxid}"),
                            toast_message(*refused))
                if service is None:
                    return (tab_state(f"not-changed-{taxid}"),
                            _not_changed(NO_SERVICE_SENTENCE))
                entry_id = service.entry_id_of(taxid)
                if entry_id is None:
                    raise PreventUpdate
                outcome = service.set_entries_enabled([entry_id], bool(value))
                if not outcome.ok:
                    # Drawn again at the held state, with the reason.
                    return (tab_state(f"not-changed-{taxid}"),
                            _not_changed(outcome.sentence))

                return tab_state(f"nested-toggle-{taxid}"), no_update

        raise PreventUpdate

    # ---------------------------------------------------------------------
    # Pathogens Table
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-pathogens-table", "children"),
            Output("watchlist-pathogen-count", "children"),
            Output("watchlist-pathogen-count", "style"),
            Output("watchlist-table-pagination", "max_value"),
            Output("watchlist-table-pagination", "active_page"),
        ],
        [
            Input("watchlist-tab-state", "data"),
            Input("watchlist-table-refresh", "data"),  # Counter to force refresh
            Input("watchlist-search-input", "value"),
            Input("taxmap-rescan-complete", "data"),  # Refresh after mapping rescan
            Input("taxmap-collection", "data"),  # Mapping data from background rescan
            Input("watchlist-table-pagination", "active_page"),
        ],
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_pathogens_table(
        tab_state: Dict, table_refresh: int, search_term: str, rescan_complete: Any,
        taxmap_collection: Dict, active_page: Optional[int], config: Dict
    ) -> Tuple[List, str, Dict, int, Any]:
        """Update the pathogens table with Kraken2 mapping status.

        Renders one page (WATCHLIST_TABLE_PAGE_SIZE rows): a large
        watchlist rendered whole put ~3,800 components / 645 pattern ids
        into the DOM and re-serialized them on every edit. Row action ids
        are keyed by taxid, so the pattern-matching callbacks are
        page-agnostic.
        """
        manager = get_watchlist_manager()

        ensure_manager_loaded(config)
        _take_on_other_instances_changes()

        entries = manager.get_entries_with_toggle_state()

        # Filter by search term: name, common name, taxid and category, as
        # the search box's placeholder says (plan 4d, D12).
        if search_term:
            search_lower = search_term.lower()
            entries = [
                e for e in entries
                if search_lower in e.get("name", "").lower()
                or search_lower in (e.get("common_name") or "").lower()
                or search_lower in str(e.get("taxid", ""))
                or search_lower in (e.get("category") or "").lower()
            ]

        if not entries:
            return (
                [html.P("No pathogens in watchlist.", className="text-muted text-center py-4")],
                "",
                {"display": "none"},
                1,
                1 if (active_page or 1) != 1 else no_update,
            )

        # Resolve the page BEFORE any per-entry work. A new search starts
        # from page 1; a page past the end (entries removed, filter
        # narrowed) clamps to the last page.
        requested_page = active_page or 1
        if ctx.triggered_id == "watchlist-search-input":
            requested_page = 1
        total_pages = max(
            1, -(-len(entries) // WATCHLIST_TABLE_PAGE_SIZE))
        page = min(requested_page, total_pages)
        page_start = (page - 1) * WATCHLIST_TABLE_PAGE_SIZE
        page_entries = entries[page_start:page_start + WATCHLIST_TABLE_PAGE_SIZE]

        # A custom species can be removed (plan 4d, D6); an entry of a
        # watchlist file can only be switched off, and so can a custom
        # species that a switched-on list also holds (removing its record
        # would leave it on the watchlist).
        service = get_watchlist_service()
        removable = service.removable_keys() if service is not None else set()
        page_entries = [dict(e, custom=e.get("manager_key") in removable)
                        for e in page_entries]

        # Build mapping dict from taxmap-collection store data
        # This data comes from the background rescan callback
        mapping_dict = {}
        if taxmap_collection and isinstance(taxmap_collection, dict):
            mappings = taxmap_collection.get("mappings", {})
            if isinstance(mappings, dict):
                # mappings is a dict with ncbi_taxid as key
                for ncbi_taxid_str, mapping_data in mappings.items():
                    try:
                        ncbi_taxid = int(ncbi_taxid_str)
                        mapping_dict[ncbi_taxid] = {
                            "confidence": mapping_data.get("confidence", "unknown"),
                            "db_taxid": mapping_data.get("db_taxid"),
                            "match_score": mapping_data.get("match_score", 0),
                            "db_name": mapping_data.get("db_name", ""),
                            "match_method": mapping_data.get("match_method", ""),
                        }
                    except (ValueError, TypeError):
                        pass
            elif isinstance(mappings, list):
                # mappings is a list of mapping dicts
                for mapping_data in mappings:
                    ncbi_taxid = mapping_data.get("ncbi_taxid")
                    if ncbi_taxid:
                        mapping_dict[ncbi_taxid] = {
                            "confidence": mapping_data.get("confidence", "unknown"),
                            "db_taxid": mapping_data.get("db_taxid"),
                            "match_score": mapping_data.get("match_score", 0),
                            "db_name": mapping_data.get("db_name", ""),
                            "match_method": mapping_data.get("match_method", ""),
                        }

        # Fallback: try global collection if store is empty
        if not mapping_dict:
            try:
                from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
                collection = get_mapping_collection()
                if collection:
                    for entry in entries:
                        taxid = entry.get("taxid", 0)
                        if taxid:
                            mapping = collection.get_mapping(taxid)
                            if mapping:
                                mapping_dict[taxid] = {
                                    "confidence": mapping.confidence.value,
                                    "db_taxid": mapping.db_taxid,
                                    "match_score": mapping.match_score,
                                    "db_name": mapping.db_name,
                                    "match_method": mapping.match_method,
                                }
            except Exception as e:
                logger.debug(f"Could not load mapping collection: {e}")

        # Index-missing banner: if the taxonomy index has not been built
        # (taxmap-collection store empty AND the global collection has no
        # entries either), the "In Database" column cannot be answered
        # yet. Say so in a banner ABOVE the table -- but still render the
        # table: the rows fall back to a neutral "Not Scanned" badge for
        # that one column, and every other control (search, toggles,
        # edit, genome status) works without the index. The earlier
        # version returned the banner INSTEAD of the table, so enabling a
        # watchlist before configuring a database hid all of its entries
        # (2026-08-17 audit, finding W9; screening itself never needed
        # the index, so the hidden entries were being screened all along).
        index_appears_empty = not mapping_dict
        index_banner = None
        if index_appears_empty:
            index_banner = dbc.Card(
                dbc.CardBody(
                    [
                        html.Div(
                            [
                                html.I(
                                    className="bi bi-database-exclamation me-2",
                                    style={"fontSize": "1.5rem"},
                                ),
                                html.Strong("Taxonomy index is empty or stale."),
                            ],
                            className="mb-2",
                        ),
                        html.P(
                            [
                                "The 'In Database' column cannot be checked "
                                "against the Kraken2 database until the "
                                "taxonomy index has been built. Click ",
                                html.Strong("Scan Database"),
                                " in the 'Verify Watchlist Against Database' "
                                "card on this tab to (re)build the index. "
                                "Enabled organisms are still screened by "
                                "name in the meantime.",
                            ],
                            className="mb-0 text-muted small",
                        ),
                    ]
                ),
                color="warning",
                outline=True,
                className="mb-3",
            )

        # Get genome status for the visible page only: has_genome /
        # has_blast_db are stat() calls, and running them for every entry
        # cost ~500 syscalls per refresh at 129 entries.
        try:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            genome_mgr = get_genome_manager()
        except Exception:
            # Degrade to no genome status rather than failing the whole table,
            # but log it: a broken genome manager silently drops every entry's
            # download/BLAST annotation, which looks identical to "no genomes".
            logger.warning("Could not load genome manager for watchlist status; "
                           "genome annotations will be omitted", exc_info=True)
            genome_mgr = None

        # Create rows with mapping info and genome status
        rows = []
        for i, entry in enumerate(page_entries, start=page_start):
            taxid = entry.get("taxid", 0)

            # Validate taxid before creating pattern-matching IDs
            try:
                taxid = int(taxid)
            except (ValueError, TypeError):
                logger.error(f"Invalid taxid for entry {entry.get('name', 'Unknown')}: {taxid}")
                continue
            if not taxid:
                logger.error(f"Zero taxid for entry {entry.get('name', 'Unknown')}, skipping")
                continue

            mapping_info = mapping_dict.get(taxid)

            # An operator-declared db_taxid is a mapping in its own right --
            # show it even before any Scan Database has run, instead of
            # "Not Scanned" (2026-08-17 reaudit, G1). The next scan
            # validates it against the loaded database.
            if mapping_info is None and entry.get("db_taxid"):
                mapping_info = {
                    "confidence": "manual",
                    "db_taxid": entry.get("db_taxid"),
                    "db_name": "",
                    "match_score": 1.0,
                    "match_method": "operator_db_taxid",
                }

            # Get genome status
            genome_info = None
            if genome_mgr and taxid:
                genome_info = {
                    "has_genome": genome_mgr.has_genome(taxid),
                    "has_blast_db": genome_mgr.has_blast_db(taxid),
                }

            try:
                rows.append(create_pathogen_row(entry, i, mapping_info, genome_info))
            except Exception as e:
                logger.error(f"Failed to create row for taxid {taxid} ({entry.get('name', 'Unknown')}): {e}")

        count = len(entries)
        children = ([index_banner] if index_banner is not None else []) + rows
        # Only emit active_page when it actually moved (search reset or
        # end-clamp); echoing the incoming value re-fires this callback.
        page_out = page if page != (active_page or 1) else no_update
        return (
            children,
            str(count),
            {"display": "inline-block"},  # Show badge when there are pathogens
            total_pages,
            page_out,
        )

    @app.callback(
        [
            Output("watchlist-startup-note", "is_open"),
            Output("watchlist-startup-note-text", "children"),
        ],
        Input("watchlist-tab-state", "data"),
        prevent_initial_call=False,
    )
    def show_watchlist_startup_note(_tab_state):
        """What the watchlist service found at boot, on every render of the
        tab until the operator dismisses it (ruling G): a state file that
        could not be opened (changes are not saved until it can be read),
        one moved aside and its previous copy used, switched-on lists that
        cannot be found, or saved records that name no organism of any
        list. A render never consumes the note, so every tab, and the
        page at ``/v2``, can state it."""
        service = get_watchlist_service()
        note = service.startup_note if service is not None else None
        if note is None or not note.sentence:
            return False, ""
        return True, note.sentence

    @app.callback(
        [
            Output("watchlist-startup-note", "is_open", allow_duplicate=True),
            Output("watchlist-startup-note-feedback", "children"),
        ],
        Input("watchlist-startup-note-dismiss", "n_clicks"),
        prevent_initial_call=True,
    )
    def dismiss_watchlist_startup_note(n_clicks):
        """The operator's Dismiss: the note is removed for the process. A
        page from another computer cannot dismiss it (C14); the refusal is
        stated inside the note."""
        if not n_clicks:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return no_update, refusal_alert(refused)
        service = get_watchlist_service()
        if service is not None:
            service.dismiss_startup_note()
        return False, None

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        [
            Input("watchlist-enable-all-btn", "n_clicks"),
            Input("watchlist-disable-all-btn", "n_clicks"),
        ],
        State("watchlist-table-refresh", "data"),
        prevent_initial_call=True,
    )
    def toggle_all_pathogens(
        enable_clicks: int,
        disable_clicks: int,
        current_refresh: int,
    ) -> Tuple[Dict, int, Any]:
        """Enable or disable ALL pathogens in the current watchlist."""
        if not ctx.triggered_id:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return no_update, no_update, toast_message(*refused)

        if not get_watchlist_manager().get_all_entries():
            raise PreventUpdate

        enable = "enable-all" in ctx.triggered_id

        # Every entry, on or off, in one write (ruling B). The service
        # addresses each entry by its stable id, so fork entries (one NCBI
        # taxid, two database nodes) are switched too: Disable All by NCBI
        # taxid once kept 4 of 129 Bioshield entries active (2026-08-24).
        service = get_watchlist_service()
        if service is None:
            return no_update, no_update, _not_changed(NO_SERVICE_SENTENCE)
        outcome = service.set_all_enabled(enable)
        if not outcome.ok:
            return no_update, no_update, _not_changed(outcome.sentence)

        new_refresh = (current_refresh or 0) + 1
        action = "enable-all" if enable else "disable-all"
        return tab_state(action), new_refresh, no_update

    # ---------------------------------------------------------------------
    # Individual Pathogen Actions
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        Input({"type": "watchlist-row-toggle", "index": ALL}, "n_clicks"),
        [
            State({"type": "watchlist-row-toggle", "index": ALL}, "id"),
            State({"type": "watchlist-row-toggle", "index": ALL}, "value"),
            State("watchlist-table-refresh", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_pathogen_entry(n_clicks: List[int], ids: List[Dict],
                              values: List[Optional[str]],
                              current_refresh: int) -> Tuple[Dict, int, Any]:
        """Switch one entry on or off.

        The button carries the state it asks for (``value`` "on" or "off",
        the opposite of the state the row shows), so two clicks answered
        before the row is drawn again ask for the same state, never a flip
        of the held one (plan 4d, decision 3). A row without that state
        changes nothing.
        """
        if not ctx.triggered_id or not any(n_clicks):
            raise PreventUpdate

        # ctx.triggered_id is the dict ID for pattern-matching callbacks
        triggered_id = ctx.triggered_id
        if not isinstance(triggered_id, dict):
            raise PreventUpdate

        taxid = triggered_id.get("index")
        if taxid is None:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return no_update, no_update, toast_message(*refused)

        service = get_watchlist_service()
        if service is None:
            return no_update, no_update, _not_changed(NO_SERVICE_SENTENCE)
        entry = get_watchlist_manager().get_entry_by_taxid(taxid)
        entry_id = service.entry_id_of(taxid) if entry is not None else None
        if entry_id is None:
            raise PreventUpdate
        wanted = None
        for id_info, value in zip(ids or [], values or []):
            if id_info.get("index") == taxid and value in ("on", "off"):
                wanted = value == "on"
        if wanted is None:
            # A row drawn without the state it asks for changes nothing: no
            # operation is a flip of the held state.
            raise PreventUpdate
        outcome = service.set_entries_enabled([entry_id], wanted)
        if not outcome.ok:
            return no_update, no_update, _not_changed(outcome.sentence)

        new_refresh = (current_refresh or 0) + 1
        return tab_state(f"toggle-{taxid}"), new_refresh, no_update

    # ---------------------------------------------------------------------
    # Edit Modal
    # ---------------------------------------------------------------------

    def _kraken_mapping(taxmap_collection, ncbi_taxid):
        """(database taxid, database name) of an NCBI taxid in the
        ``taxmap-collection`` Store, "-" for each that is not there."""
        kraken_taxid = "-"
        kraken_name = "-"
        if taxmap_collection and isinstance(taxmap_collection, dict):
            mappings = taxmap_collection.get("mappings", {})
            if isinstance(mappings, dict):
                mapping_data = mappings.get(str(ncbi_taxid), {})
            elif isinstance(mappings, list):
                mapping_data = next(
                    (m for m in mappings if m.get("ncbi_taxid") == ncbi_taxid),
                    {}
                )
            else:
                mapping_data = {}
            if mapping_data:
                db_taxid = mapping_data.get("db_taxid")
                db_name = mapping_data.get("db_name", "")
                if db_taxid:
                    kraken_taxid = str(db_taxid)
                if db_name:
                    kraken_name = db_name
        return kraken_taxid, kraken_name

    def _dialog_fields(entry) -> Tuple:
        """The dialog's field values (name to annotation) for ``entry``."""
        return (
            entry.name,
            entry.common_name or "",
            entry.threat_level.value,
            str(entry.bsl_level.value) if entry.bsl_level else "",
            entry.alert_threshold,
            entry.enabled,
            entry.notes or "",
            entry.organism_type or "",
            entry.annotation or "",
        )

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-edit-modal", "is_open"),
            Output("watchlist-edit-opened", "data"),
            Output("watchlist-edit-name", "value"),
            Output("watchlist-edit-common", "value"),
            Output("watchlist-edit-threat", "value"),
            Output("watchlist-edit-bsl", "value"),
            Output("watchlist-edit-threshold", "value"),
            Output("watchlist-edit-enabled", "value"),
            Output("watchlist-edit-notes", "value"),
            Output("watchlist-edit-organism-type", "value"),
            Output("watchlist-edit-annotation", "value"),
            Output("watchlist-edit-ncbi-taxid", "children"),
            Output("watchlist-edit-kraken-taxid", "children"),
            Output("watchlist-edit-kraken-name", "children"),
            Output("watchlist-edit-feedback", "children"),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        [
            Input({"type": "watchlist-row-edit", "index": ALL}, "n_clicks"),
            Input("watchlist-edit-save-btn", "n_clicks"),
            Input("watchlist-edit-cancel-btn", "n_clicks"),
        ],
        [
            State({"type": "watchlist-row-edit", "index": ALL}, "id"),
            State("watchlist-edit-modal", "is_open"),
            State("watchlist-edit-opened", "data"),
            State("watchlist-edit-common", "value"),
            State("watchlist-edit-threat", "value"),
            State("watchlist-edit-bsl", "value"),
            State("watchlist-edit-threshold", "value"),
            State("watchlist-edit-enabled", "value"),
            State("watchlist-edit-notes", "value"),
            State("watchlist-edit-organism-type", "value"),
            State("watchlist-edit-annotation", "value"),
            State("taxmap-collection", "data"),
        ],
        prevent_initial_call=True,
    )
    def handle_edit_modal(
        edit_clicks: List[int],
        save_clicks: int,
        cancel_clicks: int,
        edit_ids: List[Dict],
        is_open: bool,
        opened: Optional[Dict],
        common: str,
        threat: str,
        bsl: str,
        threshold: int,
        enabled: bool,
        notes: str,
        organism_type: Optional[str],
        annotation: Optional[str],
        taxmap_collection: Dict,
    ) -> Tuple:
        """Open the edit dialog, save it, or close it.

        On open the dialog keeps the entry's stable id and the values it
        opened with (``watchlist-edit-opened``). Save sends both to
        ``WatchlistService.update_entry``, which refuses when the entry was
        changed since the dialog opened (by another tab, the API or another
        instance on the project): the dialog then shows the current values
        and the sentence, and a second Save sends them (plan 4d, decision 4).
        """
        if not ctx.triggered_id:
            raise PreventUpdate

        trigger = str(ctx.triggered_id)

        # Default return values (16 outputs and the toast)
        default_return = (no_update, False, None, "", "", "moderate", "", 10, True,
                          "", "", "", "-", "-", "-", None, no_update)

        # Cancel or close
        if "cancel" in trigger:
            return default_return

        # Save
        if "save" in trigger and opened:
            refused = remote_refusal()
            if refused:
                # The dialog stays open with the edits; nothing is saved.
                return (no_update,) * 16 + (toast_message(*refused),)
            service = get_watchlist_service()
            if service is None:
                return ((no_update, True) + (no_update,) * 13
                        + (dbc.Alert(NO_SERVICE_SENTENCE, color="danger",
                                     className="mt-2 py-2"), no_update))
            fields = {
                "common_name": common or "",
                "threat_level": threat or "moderate",
                "bsl_level": bsl or None,
                # An empty threshold box keeps Dash's default of 10.
                "alert_threshold": threshold if threshold not in (None, "") else 10,
                "enabled": bool(enabled),
                "notes": notes or "",
                "organism_type": organism_type or None,
                "annotation": annotation or "",
            }
            outcome = service.update_entry(opened.get("entry_id"), fields,
                                           opened.get("values") or {})
            if outcome.ok:
                return (tab_state(f"edit-{opened.get('entry_id')}"),) \
                    + default_return[1:]
            feedback = dbc.Alert(outcome.sentence, color="warning",
                                 className="mt-2 py-2")
            if outcome.code == CHANGED_SINCE_OPENED:
                # The current values replace the edits, and are what the
                # next Save is checked against.
                key = service.key_of(opened.get("entry_id"))
                entry = (get_watchlist_manager().get_entry_by_taxid(key)
                         if key is not None else None)
                if entry is not None:
                    held = dict(opened, values=entry_values(entry))
                    return ((no_update, True, held) + _dialog_fields(entry)
                            + (no_update, no_update, no_update, feedback, no_update))
            return (no_update, True) + (no_update,) * 13 + (feedback, no_update)

        # Open modal for edit
        if any(edit_clicks):
            # ctx.triggered_id is already the dict for pattern-matching callbacks
            triggered_id = ctx.triggered_id
            if not isinstance(triggered_id, dict):
                raise PreventUpdate
            taxid = triggered_id.get("index")

            manager = get_watchlist_manager()
            service = get_watchlist_service()
            entry = manager.get_entry_by_taxid(taxid)
            entry_id = (service.entry_id_of(taxid)
                        if service is not None and entry is not None else None)
            if entry is not None:
                # The row index is the manager's storage key; NCBI-scoped
                # lookups (taxmap, the displayed NCBI id) use the entry's own
                # taxid, which differs from the key for fork entries.
                ncbi_taxid = entry.taxid
                kraken_taxid, kraken_name = _kraken_mapping(
                    taxmap_collection, ncbi_taxid)
                held = {"entry_id": entry_id, "key": taxid,
                        "values": entry_values(entry)}
                return (
                    (no_update, True, held)
                    + _dialog_fields(entry)
                    + (str(ncbi_taxid), kraken_taxid, kraken_name, None,
                       no_update)
                )

        raise PreventUpdate

    # ---------------------------------------------------------------------
    # API Validation
    # ---------------------------------------------------------------------

    @app.callback(
        Output("watchlist-validate-request", "data"),
        Output("toast-message", "data", allow_duplicate=True),
        [
            Input("watchlist-validate-all-btn", "n_clicks"),
            Input({"type": "watchlist-row-validate", "index": ALL}, "n_clicks"),
        ],
        prevent_initial_call=True,
    )
    def request_validation(validate_all: int, validate_row_clicks: List[int]):
        """Main-process gate in front of the background validation.

        The per-row ``watchlist-row-validate`` buttons are pattern-matching
        inputs (index=ALL); rendering the table ADDS them, and Dash fires
        their callbacks on that addition even with prevent_initial_call.
        When the background worker took the buttons as its own Inputs, its
        ``running=`` clause opened the "Validating Entries" modal the moment
        the worker was dispatched, and the modal stayed up for the seconds the
        DiskcacheManager spawn took before the body's own guard raised
        PreventUpdate -- on every page load, since the table renders at
        start. A real click carries a positive n_clicks as the triggered
        value; a component-add render carries None (or 0). Only a genuine
        click writes the request the worker fires from.
        """
        if not ctx.triggered_id:
            raise PreventUpdate
        triggered_value = ctx.triggered[0].get("value") if ctx.triggered else None
        if not triggered_value:
            raise PreventUpdate
        # The worker serves no request, so a page on another machine is
        # refused here (C14, extended by the owner's answer of 2026-12-03).
        refused = remote_refusal()
        if refused:
            return no_update, toast_message(*refused)
        if (
            isinstance(ctx.triggered_id, dict)
            and ctx.triggered_id.get("type") == "watchlist-row-validate"
        ):
            return {"scope": "row", "taxid": ctx.triggered_id.get("index"),
                    "requested_at": datetime.now().isoformat()}, no_update
        return {"scope": "all", "requested_at": datetime.now().isoformat()}, no_update

    @app.callback(
        Output("watchlist-validation-results", "data"),
        Input("watchlist-validate-request", "data"),
        [
            State("watchlist-api-options", "value"),
            State("app-config", "data"),
        ],
        background=True,
        manager=background_callback_manager,
        progress=[
            Output("watchlist-progress-bar", "value"),
            Output("watchlist-progress-text", "children"),
            Output("watchlist-progress-detail", "children"),
        ],
        running=[
            (Output("watchlist-progress-modal", "is_open"), True, False),
            (Output("watchlist-validate-all-btn", "disabled"), True, False),
        ],
        prevent_initial_call=True,
    )
    def validate_entries(
        set_progress,
        request: Optional[Dict],
        api_options: List[str],
        config: Optional[Dict],
    ):
        """Validate watchlist entries against NCBI/GTDB in a background worker.

        Runs in a DiskcacheManager worker so the (potentially multi-minute)
        NCBI/GTDB probes never hold the Werkzeug request thread. The
        WatchlistManager singleton is empty in this worker, so it is loaded
        from the project's state file (``ensure_manager_loaded``); the
        per-entry results are returned as WatchlistEntry.to_dict() payloads,
        each with the entry's stable ``entry_id``, via the
        watchlist-validation-results store, and
        apply_background_validation_results (main process) records them
        through the watchlist service (``apply_verification``), which saves
        them in the state file and loads them into the singleton the table
        reads. set_progress drives the
        modal progress bar; the modal open/close and button-disable are
        handled by the running= clause. Fires only from the request Store that
        request_validation writes for a genuine click (see there for why the
        buttons are not this callback's Inputs).
        """
        if not request or not isinstance(request, dict):
            raise PreventUpdate

        use_ncbi = "ncbi" in (api_options or [])
        use_gtdb = "gtdb" in (api_options or [])
        offline_mode = bool((config or {}).get("offline_mode", False))

        # The operator's checkboxes are honoured as given. This used to be
        # narrowed to the loaded database's detected nomenclature, which was
        # the wrong question: validate_entry_via_api looks up the WATCHLIST
        # ENTRY's own name and taxid, never a database node name, so the
        # Kraken2 database's nomenclature says nothing about which service
        # can answer. On a GTDB-nomenclature build the narrowing disabled
        # NCBI -- while 76 of 129 bioshield_agents entries are name-only and
        # NCBI's search_by_name is exactly what resolves them (2026-08-19).
        # The stall it guarded against is handled where it belongs: the
        # per-host circuit breaker, and the pseudo-taxid refusal inside
        # NCBIClient.get_by_taxid that keeps graft ids out of esummary.
        if not use_ncbi and not use_gtdb:
            return {"error": "no_databases"}

        # The singleton is empty in this worker process: load it from the
        # project's state file, as the app process holds it.
        ensure_manager_loaded(config)
        manager = get_watchlist_manager()

        if request.get("scope") == "all":
            entries = manager.get_entries_with_toggle_state()
            # manager_key, not the dict taxid: a fork pair shares the NCBI
            # taxid, so validating by "taxid" hit one entry twice and the
            # other never. The API call itself uses the resolved entry's own
            # NCBI taxid/name (validate_entry_via_api).
            taxids_to_validate = [
                e.get("manager_key") or e.get("taxid") for e in entries
            ]
        elif request.get("scope") == "row":
            taxid = request.get("taxid")
            taxids_to_validate = [taxid] if taxid else []
        else:
            taxids_to_validate = []

        taxids_to_validate = [t for t in taxids_to_validate if t is not None]
        if not taxids_to_validate:
            return {"error": "no_entries"}

        total = len(taxids_to_validate)
        apis_used = [a for a, on in (("NCBI", use_ncbi), ("GTDB", use_gtdb)) if on]
        api_label = f"APIs: {', '.join(apis_used)}"
        set_progress((0, f"Validating 0/{total}", api_label))

        def _progress(current: int, total_: int) -> None:
            pct = int(current / total_ * 100) if total_ else 100
            set_progress((pct, f"Validating {current}/{total_}", api_label))

        # The stable id names each entry in the main process (a fork pair
        # shares the NCBI taxid, and storage keys depend on load order). It
        # is taken BEFORE the check: verification can fill a name-only
        # entry's NCBI taxid, which changes the id, and the main process
        # still holds the entry under the old one.
        ids_before: Dict[int, str] = {}
        for taxid in taxids_to_validate:
            try:
                entry = manager._entries.get(int(taxid))
            except (TypeError, ValueError):
                entry = None
            if entry is not None:
                ids_before[int(taxid)] = entry_ref(entry).id

        summary = manager.bulk_validate_entries(
            taxids=taxids_to_validate,
            use_ncbi=use_ncbi,
            use_gtdb=use_gtdb,
            progress_callback=_progress,
            offline_mode=offline_mode,
        )

        # Serialize the entries we just validated for the main process.
        payloads = []
        for taxid in taxids_to_validate:
            try:
                entry = manager._entries.get(int(taxid))
            except (TypeError, ValueError):
                entry = None
            if entry is not None:
                payloads.append({**entry.to_dict(),
                                 "entry_id": ids_before.get(int(taxid))
                                 or entry_ref(entry).id})

        validated = summary.get("validated", 0)
        set_progress((100, f"Validated {validated} of {total} entries", api_label))

        return {
            "results": payloads,
            "validated": validated,
            "failed": summary.get("failed", 0),
            "total": total,
            "apis": apis_used,
            "offline": offline_mode,
            # {host: human reason} when an API host failed -- lets the toast
            # explain a partial result instead of a silent count.
            "api_failures": summary.get("api_failures") or {},
        }

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        Input("watchlist-validation-results", "data"),
        State("watchlist-table-refresh", "data"),
        prevent_initial_call=True,
    )
    def apply_background_validation_results(payload, current_refresh):
        """Record the background verification's results through the
        watchlist service (``apply_verification``): one change that saves
        them in the state file and loads them into the main-process
        WatchlistManager, then refresh the table. A change the service
        refuses is stated and nothing is refreshed."""
        if not payload:
            raise PreventUpdate

        if payload.get("error") == "no_databases":
            return no_update, no_update, {
                "type": "warning",
                "title": "No databases selected",
                "message": "Tick NCBI and/or GTDB in the Databases section before verifying.",
            }
        if payload.get("error") == "no_entries":
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return no_update, no_update, toast_message(*refused)

        service = get_watchlist_service()
        if service is None:
            return no_update, no_update, _not_changed(NO_SERVICE_SENTENCE)
        outcome = service.apply_verification(payload.get("results") or [])
        if not outcome.ok:
            return no_update, no_update, _not_changed(outcome.sentence)

        validated = payload.get("validated", 0)
        total = payload.get("total", 0)
        failed = payload.get("failed", 0)
        apis = payload.get("apis", [])
        api_failures = payload.get("api_failures") or {}
        detail = f"APIs: {', '.join(apis) if apis else 'none'}"
        if payload.get("offline"):
            detail += " | offline mode: cached data only"
        elif failed:
            detail += f" | {failed} failed"
        # Name the failing host(s) and cause so a partial result is explained
        # (e.g. "GTDB: SSL certificate verification failed") rather than a
        # silent low count from a tripped circuit breaker.
        if api_failures:
            reasons = "; ".join(f"{host} {reason}" for host, reason in api_failures.items())
            detail += f" | {reasons}"

        new_refresh = (current_refresh or 0) + 1
        # A check whose results named no entry the watchlist holds (it
        # changed meanwhile) applied nothing: a warning, never a success.
        applied_nothing = outcome.code != OK
        toast = {
            "type": ("warning" if failed or applied_nothing
                     else "success" if validated else "info"),
            "title": "Validation complete",
            "message": (f"Validated {validated} of {total} entries. "
                        f"{outcome.sentence} {detail}"),
        }
        return (tab_state(f"validate-{validated}-{outcome.version}"),
                new_refresh, toast)

    # ---------------------------------------------------------------------
    # API Details Modal
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-api-modal", "is_open"),
            Output("watchlist-api-modal-title", "children"),
            Output("watchlist-api-modal-content", "children"),
        ],
        [
            Input({"type": "watchlist-row-validated", "index": ALL}, "n_clicks"),
            Input("watchlist-api-modal-close-btn", "n_clicks"),
        ],
        State({"type": "watchlist-row-validated", "index": ALL}, "id"),
        prevent_initial_call=True,
    )
    def show_api_details(
        validated_clicks: List[int],
        close_clicks: int,
        validated_ids: List[Dict],
    ) -> Tuple:
        """Show API validation details modal."""
        if not ctx.triggered_id:
            raise PreventUpdate

        triggered_id = ctx.triggered_id

        if triggered_id == "watchlist-api-modal-close-btn":
            return False, "", html.Div()

        if any(validated_clicks):
            if not isinstance(triggered_id, dict):
                raise PreventUpdate
            taxid = triggered_id.get("index")

            manager = get_watchlist_manager()
            entry = manager.get_entry_by_taxid(taxid)
            if entry and entry.validated:
                entry_dict = entry.to_dict()
                return (
                    True,
                    f"Validation Details: {entry.name}",
                    create_api_details_content(entry_dict),
                )

        raise PreventUpdate

    # ---------------------------------------------------------------------
    # Add Custom Species
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-lookup-section", "style"),
            Output("watchlist-lookup-results", "children"),
            Output("api-lookup-result", "data"),
        ],
        Input("watchlist-lookup-btn", "n_clicks"),
        [
            State("watchlist-add-name", "value"),
            State("watchlist-add-taxid", "value"),
            State("watchlist-api-options", "value"),
            State("app-config", "data"),
        ],
        # Live NCBI + GTDB HTTP with 5 s timeouts and rate-limit sleeps --
        # up to ~20 s. It ran synchronously on the request thread with no
        # feedback (flagged in round 1, fixed in round 2); pure I/O, no
        # singleton writes, so plain background with a spinner suffices.
        background=True,
        manager=background_callback_manager,
        progress=[
            Output("watchlist-lookup-section", "style", allow_duplicate=True),
            Output("watchlist-lookup-results", "children", allow_duplicate=True),
        ],
        running=[(Output("watchlist-lookup-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def lookup_species(
        set_progress,
        n_clicks: int,
        name: str,
        taxid: Optional[int],
        api_options: list,
        config: Optional[Dict],
    ) -> Tuple:
        """Look up species in NCBI/GTDB APIs (background worker)."""
        if not n_clicks or not name:
            raise PreventUpdate

        use_ncbi = "ncbi" in (api_options or [])
        use_gtdb = "gtdb" in (api_options or [])
        offline_mode = bool((config or {}).get("offline_mode", False))

        # No narrowing by database profile; see the note in validate_entries.
        if not use_ncbi and not use_gtdb:
            return (
                {"display": "block"},
                html.P(
                    "Select at least one database (NCBI or GTDB).",
                    className="text-warning",
                ),
                None,
            )

        try:
            sources = " and ".join(
                s for s, on in (("NCBI", use_ncbi), ("GTDB", use_gtdb)) if on)
            set_progress((
                {"display": "block"},
                dbc.Alert([
                    dbc.Spinner(size="sm", spinner_class_name="me-2"),
                    f"Querying {sources} for '{name}'...",
                ], color="info", className="py-2"),
            ))
            from nanometa_live.core.taxonomy.taxonomy_api import lookup_species as api_lookup
            result = api_lookup(name, use_ncbi=use_ncbi, use_gtdb=use_gtdb, offline_mode=offline_mode)

            ncbi_result = None
            gtdb_result = None

            if result.get("ncbi_result"):
                ncbi = result["ncbi_result"]
                ncbi_result = {
                    "taxid": ncbi.taxid,
                    "sciname": ncbi.sciname,
                    "commonname": ncbi.commonname,
                    "rank": ncbi.rank,
                    "ncbi_link": ncbi.ncbi_link,
                    "lineage": ncbi.lineage,
                }

            if result.get("gtdb_result"):
                gtdb = result["gtdb_result"]
                gtdb_result = {
                    "species": gtdb.species,
                    "gtdb_taxonomy": gtdb.gtdb_taxonomy,
                    "gtdb_link": gtdb.gtdb_link,
                }

            return (
                {"display": "block"},
                create_api_lookup_result(ncbi_result, gtdb_result),
                {"ncbi": ncbi_result, "gtdb": gtdb_result},
            )

        except ImportError:
            return (
                {"display": "block"},
                html.P("Taxonomy API not available.", className="text-danger"),
                None,
            )
        except Exception as e:
            return (
                {"display": "block"},
                html.P(f"Lookup failed: {e}", className="text-danger"),
                None,
            )

    @app.callback(
        [
            Output("watchlist-add-name", "value", allow_duplicate=True),
            Output("watchlist-add-taxid", "value", allow_duplicate=True),
        ],
        [
            Input("watchlist-use-ncbi-btn", "n_clicks"),
            Input("watchlist-use-gtdb-btn", "n_clicks"),
        ],
        State("api-lookup-result", "data"),
        prevent_initial_call=True,
    )
    def use_api_result(
        use_ncbi: int,
        use_gtdb: int,
        lookup_result: Dict,
    ) -> Tuple:
        """Use API lookup result to populate form."""
        if not ctx.triggered_id or not lookup_result:
            raise PreventUpdate

        trigger = str(ctx.triggered_id)

        if "ncbi" in trigger and lookup_result.get("ncbi"):
            ncbi = lookup_result["ncbi"]
            return ncbi.get("sciname", ""), ncbi.get("taxid", "")
        elif "gtdb" in trigger and lookup_result.get("gtdb"):
            gtdb = lookup_result["gtdb"]
            return gtdb.get("species", ""), ""

        raise PreventUpdate

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-add-feedback", "children"),
            Output("watchlist-add-name", "value", allow_duplicate=True),
            Output("watchlist-add-taxid", "value", allow_duplicate=True),
            Output("watchlist-add-threat", "value", allow_duplicate=True),
            Output("watchlist-add-threshold", "value", allow_duplicate=True),
            Output("watchlist-add-organism-type", "value", allow_duplicate=True),
            Output("watchlist-add-annotation", "value", allow_duplicate=True),
            Output("watchlist-lookup-section", "style", allow_duplicate=True),
        ],
        Input("watchlist-add-btn", "n_clicks"),
        [
            State("watchlist-add-name", "value"),
            State("watchlist-add-taxid", "value"),
            State("watchlist-add-db-taxid", "value"),
            State("watchlist-add-threat", "value"),
            State("watchlist-add-threshold", "value"),
            State("watchlist-add-organism-type", "value"),
            State("watchlist-add-annotation", "value"),
            State("api-lookup-result", "data"),
        ],
        prevent_initial_call=True,
    )
    def add_custom_species(
        n_clicks: int,
        name: str,
        taxid: Optional[int],
        db_taxid: Optional[int],
        threat: str,
        threshold: int,
        organism_type: Optional[str],
        annotation: Optional[str],
        lookup_result: Dict,
    ) -> Tuple:
        """Add a custom species to the watchlist."""
        if not n_clicks or not name:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return (no_update, refusal_alert(refused), *([no_update] * 7))

        entry_data = {
            "name": name.strip(),
            "taxid": taxid or None,
            "db_taxid": db_taxid or None,  # GTDB/custom DB taxid
            "threat_level": threat or "moderate",
            "alert_threshold": threshold if threshold not in (None, "") else 10,
            "organism_type": organism_type or None,
            "annotation": (annotation or "").strip(),
        }

        # Add the lookup's fields when there is a result; the API's Add
        # custom species records the same ones (``lookup_fields``).
        from nanometa_live.viewmodels.watchlist import (
            LookupNotUnderstood, lookup_fields)
        try:
            entry_data.update(lookup_fields(
                lookup_result or None, has_taxid=bool(entry_data["taxid"])))
        except LookupNotUnderstood:
            logger.warning("Add custom species: the lookup result was not "
                           "understood and is not recorded")

        # The service checks the numbers and duplicates
        # (``custom_species_problem``) and saves the species to the state
        # file; a refusal is stated beside the form with its sentence.
        service = get_watchlist_service()
        if service is None:
            return (no_update,
                    dbc.Alert(NO_SERVICE_SENTENCE, color="danger", duration=6000),
                    *([no_update] * 7))
        outcome = service.add_custom(entry_data)
        if not outcome.ok:
            color = "warning" if outcome.code == INVALID else "danger"
            return (no_update, dbc.Alert(outcome.sentence, color=color, duration=6000),
                    *([no_update] * 7))
        return (
            tab_state(f"add-{outcome.version}"),
            dbc.Alert(outcome.sentence, color="success", duration=3000),
            "",  # Clear name
            "",  # Clear taxid
            "moderate",  # Reset threat
            10,  # Reset threshold
            "",  # Reset organism type
            "",  # Clear annotation
            {"display": "none"},  # Hide lookup section
        )

    # ---------------------------------------------------------------------
    # Remove a custom species (plan 4d, D6)
    # ---------------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-remove-modal", "is_open"),
            Output("watchlist-remove-target", "data"),
            Output("watchlist-remove-name", "children"),
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-table-refresh", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        [
            Input({"type": "watchlist-row-remove", "index": ALL}, "n_clicks"),
            Input("watchlist-remove-confirm-btn", "n_clicks"),
            Input("watchlist-remove-cancel-btn", "n_clicks"),
        ],
        [
            State("watchlist-remove-target", "data"),
            State("watchlist-table-refresh", "data"),
        ],
        prevent_initial_call=True,
    )
    def handle_remove_custom(row_clicks, confirm_clicks, cancel_clicks,
                             target, current_refresh):
        """Remove a custom species after a confirmation.

        Only a custom species has a Remove control; an entry of a watchlist
        file can be switched off, not removed. The click on the row opens
        the confirmation and changes nothing; Remove in the dialog calls
        ``WatchlistService.remove_custom``.
        """
        trigger = ctx.triggered_id
        if not trigger:
            raise PreventUpdate
        closed = (False, None, "", no_update, no_update, no_update)
        if trigger == "watchlist-remove-cancel-btn":
            return closed
        if trigger == "watchlist-remove-confirm-btn":
            if not confirm_clicks or not target:
                raise PreventUpdate
            refused = remote_refusal()
            if refused:
                return closed[:5] + (toast_message(*refused),)
            service = get_watchlist_service()
            if service is None:
                return closed[:5] + (_not_changed(NO_SERVICE_SENTENCE),)
            outcome = service.remove_custom(target.get("entry_id"))
            if not outcome.ok:
                return closed[:5] + (_not_changed(outcome.sentence),)
            return (False, None, "", tab_state(f"remove-{outcome.version}"),
                    (current_refresh or 0) + 1,
                    toast_message("Watchlist", outcome.sentence, "success"))
        # A row's Remove: rows added by a new page re-fire this ALL input
        # with their current clicks; act only on a real click.
        clicked = ctx.triggered[0].get("value") if ctx.triggered else None
        if not isinstance(trigger, dict) or not clicked:
            raise PreventUpdate
        key = trigger.get("index")
        entry = get_watchlist_manager().get_entry_by_taxid(key)
        service = get_watchlist_service()
        if entry is None or service is None:
            raise PreventUpdate
        entry_id = service.entry_id_of(key)
        if entry_id is None or key not in service.removable_keys():
            raise PreventUpdate
        return (True, {"entry_id": entry_id, "name": entry.name}, entry.name,
                no_update, no_update, no_update)

    # ---------------------------------------------------------------------
    # File Upload
    # ---------------------------------------------------------------------

    def _render_import_result(result):
        """Pure renderer: the finished import's result dict -> feedback alert.

        No I/O and no singleton access, so the finalize callback can reuse
        it and it is unit-testable on its own.
        """
        if result.get("invalid_errors"):
            return dbc.Alert([
                html.Strong("Invalid watchlist file"),
                html.Ul(
                    [html.Li(e, className="small")
                     for e in result["invalid_errors"]],
                    className="mb-0 ps-3",
                ),
            ], color="danger", duration=10000)

        if not result.get("success"):
            return dbc.Alert(
                f"Import failed: {result.get('message', 'see logs')}",
                color="danger", duration=8000,
            )

        filename = result.get("filename", "")
        no_taxid = result.get("no_taxid") or []
        verb = "Replaced" if result.get("overwrite") else "Imported"
        body = [
            html.Div([
                html.I(className="bi bi-check-circle me-2"),
                html.Strong(f"{verb}: {filename}"),
            ]),
            html.Small(
                f"{result.get('count', 0)} pathogens added. "
                f"Saved to {result.get('dest_dir', '')}",
                className="text-muted d-block mt-1",
            ),
        ]
        if no_taxid:
            shown = ", ".join(no_taxid[:5])
            if len(no_taxid) > 5:
                shown += f", and {len(no_taxid) - 5} more"
            body.append(html.Small(
                [
                    html.I(className="bi bi-exclamation-triangle me-2"),
                    html.Strong(
                        f"{len(no_taxid)} entr"
                        f"{'y has' if len(no_taxid) == 1 else 'ies have'} "
                        "no taxonomy ID: "
                    ),
                    f"{shown}. These are shown and counted but cannot match "
                    "a Kraken2 report. Add taxid_ncbi (or db_taxid) to each, "
                    "or resolve them with Verify Taxonomy IDs.",
                ],
                className="d-block mt-2 text-warning-emphasis",
            ))

        return dbc.Alert(
            body,
            color="warning" if no_taxid else "success",
            duration=12000 if no_taxid else 8000,
        )

    def _pending_upload_dir(loader) -> Path:
        """Directory holding decoded uploads awaiting import/confirmation.

        Lives beside the user watchlists (dot-prefixed, so discovery's
        ``*.yaml`` iteration of the parent never sees it) instead of round-
        tripping the ~120 KB base64 blob through the browser via the
        pending Store, which is what the confirm-replace flow used to do.
        """
        return Path(loader.user_watchlist_dir) / ".pending"

    def _write_pending_upload(loader, contents, dest_name) -> Path:
        """Base64-decode a dcc.Upload payload into the pending directory."""
        import base64

        _content_type, content_string = contents.split(",")
        decoded = base64.b64decode(content_string)
        pending_dir = _pending_upload_dir(loader)
        pending_dir.mkdir(parents=True, exist_ok=True)
        pending_path = pending_dir / dest_name
        pending_path.write_bytes(decoded)
        return pending_path

    def _discard_pending_upload(path_str) -> None:
        """Remove a staged upload. The path comes back from a browser-held
        Store, so only a file directly inside the pending directory is
        removed; any other path is left alone."""
        if not path_str:
            return
        from nanometa_live.core.watchlist.watchlist_loader import get_watchlist_loader
        try:
            pending_dir = _pending_upload_dir(get_watchlist_loader()).resolve()
            target = Path(path_str).resolve()
        except (OSError, RuntimeError, TypeError, ValueError):
            return
        if target.parent != pending_dir or (target.exists() and not target.is_file()):
            logger.warning("Not removing %s: it is not a staged upload", path_str)
            return
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not remove staged upload %s: %s", path_str, exc)

    def _replace_offer_alert(message: str) -> dbc.Alert:
        """The confirm-or-cancel offer shown on a replaceable collision."""
        return dbc.Alert([
            html.Div([
                html.I(className="bi bi-exclamation-triangle me-2"),
                html.Strong("File already exists. "),
                message,
            ], className="mb-2"),
            dbc.Button(
                "Replace existing", id="watchlist-upload-replace-btn",
                color="warning", size="sm", className="me-2",
            ),
            dbc.Button(
                "Cancel", id="watchlist-upload-cancel-btn",
                color="secondary", size="sm", outline=True,
            ),
        ], color="warning")

    @app.callback(
        [
            Output("watchlist-upload-feedback", "children"),
            Output("watchlist-upload-pending", "data"),
            Output("watchlist-import-request", "data"),
        ],
        Input("watchlist-upload", "contents"),
        State("watchlist-upload", "filename"),
        running=[(Output("watchlist-upload", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def handle_upload(contents: str, filename: str) -> Tuple:
        """Accept a watchlist upload and hand it to the background importer.

        Thin on purpose: decode the payload to a pending file, classify
        collisions, and write the import request Store. The parsing,
        per-entry validation and copy happen in import_watchlist_worker
        (background, with the progress modal); session side effects happen
        in finalize_watchlist_import (main process). The synchronous
        predecessor parsed a 129-entry file 5-6 times on the request
        thread with no feedback -- a frozen screen.
        """
        if not contents or not filename:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update, no_update

        from nanometa_live.core.watchlist.watchlist_loader import get_watchlist_loader

        pending_path = None
        try:
            loader = get_watchlist_loader()
            dest_name = loader.sanitize_upload_name(filename)
            if dest_name is None:
                return (
                    dbc.Alert(f"'{filename}' is not a usable watchlist "
                              f"file name.", color="danger", duration=8000),
                    None,
                    no_update,
                )

            pending_path = _write_pending_upload(loader, contents, dest_name)

            # A collision with the operator's OWN earlier file is offered as
            # a confirmed replacement; shadowing a built-in list stays
            # refused (finding W2 -- the refusal used to promise "confirm
            # the replacement" while no confirm control existed).
            collision = loader.classify_upload_collision(filename)
            if collision is not None:
                kind, message = collision
                if kind == "builtin":
                    _discard_pending_upload(str(pending_path))
                    return (
                        dbc.Alert(f"Import failed: {message}", color="danger",
                                  duration=10000),
                        None,
                        no_update,
                    )
                # Only the file's location crosses the browser now; the
                # decoded bytes used to round-trip as a ~120 KB base64 blob.
                return (
                    _replace_offer_alert(message),
                    {"path": str(pending_path), "filename": filename},
                    no_update,
                )

            return (
                dbc.Alert([
                    dbc.Spinner(size="sm", spinner_class_name="me-2"),
                    f"Importing {filename}...",
                ], color="info", className="py-2"),
                None,
                {"path": str(pending_path), "filename": filename,
                 "overwrite": False, "nonce": os.urandom(4).hex()},
            )

        except Exception as e:
            if pending_path is not None:
                _discard_pending_upload(str(pending_path))
            return (
                dbc.Alert(f"Upload failed: {e}", color="danger", duration=8000),
                None,
                no_update,
            )

    @app.callback(
        Output("watchlist-import-result", "data"),
        Input("watchlist-import-request", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[
            Output("watchlist-progress-bar", "value", allow_duplicate=True),
            Output("watchlist-progress-text", "children", allow_duplicate=True),
            Output("watchlist-progress-detail", "children", allow_duplicate=True),
        ],
        running=[
            (Output("watchlist-progress-modal", "is_open", allow_duplicate=True),
             True, False),
            (Output("watchlist-upload", "disabled", allow_duplicate=True),
             True, False),
        ],
        prevent_initial_call=True,
    )
    def import_watchlist_worker(set_progress, request: Dict):
        """Background half of the watchlist import: file I/O only.

        Runs in a DiskcacheManager worker process, so it must not touch
        the WatchlistManager singleton, the loader caches the live app
        reads, or any dcc.Store the finalize callback owns -- none of
        those mutations would reach the main process. The file on disk is
        its only product; finalize_watchlist_import applies the session
        side effects.
        """
        if not request or not request.get("path"):
            raise PreventUpdate

        from nanometa_live.core.watchlist.watchlist_loader import get_watchlist_loader

        filename = request.get("filename", "")
        pending_path = Path(request["path"])
        result = {
            "nonce": request.get("nonce"),
            "filename": filename,
            "path": str(pending_path),
            "overwrite": bool(request.get("overwrite")),
            "success": False,
        }
        try:
            if not pending_path.exists():
                result["message"] = (
                    "The uploaded file is no longer available (the server "
                    "may have restarted). Upload it again."
                )
                return result

            loader = get_watchlist_loader()
            set_progress((5, "Validating watchlist...", filename))

            def _entry_progress(done, total):
                set_progress((
                    5 + int(75 * done / max(total, 1)),
                    f"Validating entries ({done}/{total})...",
                    filename,
                ))

            is_valid, errors, parsed = loader.validate_and_parse(
                pending_path, progress_cb=_entry_progress)
            if not is_valid:
                result["invalid_errors"] = errors
                return result

            set_progress((85, "Checking taxonomy IDs...", filename))
            no_taxid = loader.entries_without_taxid(parsed)

            set_progress((92, "Saving watchlist...", filename))
            success, message = loader.import_watchlist(
                pending_path, destination="user", file_name=filename,
                overwrite=result["overwrite"], parsed=parsed,
            )
            result["success"] = success
            result["message"] = message
            if success:
                dest_name = loader.sanitize_upload_name(filename)
                result["dest_name"] = dest_name
                result["watchlist_id"] = Path(dest_name).stem
                result["dest_dir"] = str(loader.user_watchlist_dir)
                result["count"] = len((parsed or {}).get("pathogens") or [])
                result["no_taxid"] = no_taxid
            set_progress((100, "Activating...", filename))
            return result
        except Exception as e:
            logger.error(f"Watchlist import failed: {e}", exc_info=True)
            result["message"] = str(e)
            return result

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-upload-feedback", "children", allow_duplicate=True),
        ],
        Input("watchlist-import-result", "data"),
        prevent_initial_call=True,
    )
    def finalize_watchlist_import(result: Dict) -> Tuple:
        """Main-process half of the import: the watchlist change + render.

        The worker ran in a separate OS process and only wrote the file.
        The watchlist service switches the imported list on
        (``adopt_imported_list``): it reads the file's current content, so
        a replaced file's removed entries stop being screened, saves the
        change in the state file and loads it into the WatchlistManager
        singleton. The tab-state bump re-renders the watchlist views. A
        change the service refuses is stated below the import's result.
        """
        if not result:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return no_update, refusal_alert(refused)

        _discard_pending_upload(result.get("path"))

        if not result.get("success"):
            return no_update, _render_import_result(result)

        # The destination name must come from the same sanitizer
        # import_watchlist used -- deriving it from the raw browser filename
        # made the two disagree for any name the sanitizer changed, so the
        # file was imported but never activated while the alert still
        # claimed success (finding W1).
        dest_file = Path(result.get("dest_dir", "")) / result.get("dest_name", "")
        service = get_watchlist_service()
        if service is None:
            sentence = NO_SERVICE_SENTENCE
        else:
            outcome = service.adopt_imported_list(dest_file)
            sentence = None if outcome.ok else outcome.sentence
        if sentence is not None:
            return no_update, html.Div([
                _render_import_result(result),
                dbc.Alert(sentence, color="warning", className="mt-2"),
            ])

        filename = result.get("filename", "")
        return tab_state(f"upload-{filename}"), _render_import_result(result)

    @app.callback(
        [
            Output("watchlist-upload-feedback", "children", allow_duplicate=True),
            Output("watchlist-upload-pending", "data", allow_duplicate=True),
            Output("watchlist-import-request", "data", allow_duplicate=True),
        ],
        Input("watchlist-upload-replace-btn", "n_clicks"),
        State("watchlist-upload-pending", "data"),
        prevent_initial_call=True,
    )
    def handle_replace_upload(n_clicks: int, pending: Dict) -> Tuple:
        """Operator confirmed replacing their existing watchlist file."""
        if not n_clicks or not pending:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update, no_update

        filename = pending.get("filename", "")
        return (
            dbc.Alert([
                dbc.Spinner(size="sm", spinner_class_name="me-2"),
                f"Replacing {filename}...",
            ], color="info", className="py-2"),
            None,
            {"path": pending.get("path"), "filename": filename,
             "overwrite": True, "nonce": os.urandom(4).hex()},
        )

    @app.callback(
        [
            Output("watchlist-upload-feedback", "children", allow_duplicate=True),
            Output("watchlist-upload-pending", "data", allow_duplicate=True),
        ],
        Input("watchlist-upload-cancel-btn", "n_clicks"),
        State("watchlist-upload-pending", "data"),
        prevent_initial_call=True,
    )
    def handle_cancel_replace(n_clicks: int, pending: Optional[Dict]) -> Tuple:
        """Operator declined the replacement; drop the pending upload.

        Not refused for a page from another computer: it removes only a
        file staged under ``.pending/`` (``_discard_pending_upload`` refuses
        any other path), which no other action reads, and the watchlist
        itself is not touched (fence allow-list,
        tests/test_dash_refuses_remote_changes.py)."""
        if not n_clicks:
            raise PreventUpdate
        if pending:
            _discard_pending_upload(pending.get("path"))
        return (
            dbc.Alert("Upload cancelled; the existing file was kept.",
                      color="secondary", duration=5000),
            None,
        )

    # ---------------------------------------------------------------------
    # Download the current watchlist as YAML
    # ---------------------------------------------------------------------

    @app.callback(
        Output("watchlist-download", "data"),
        Input("watchlist-download-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def handle_download_watchlist(n_clicks):
        """Serialise the active watchlist selection to a shareable YAML file.

        Species added through "Add custom species" are not written to any
        watchlist file, so this is the only way to turn a curated selection
        into a file that can be re-imported or handed to another operator.
        """
        if not n_clicks:
            raise PreventUpdate

        # One definition with the API's GET /watchlist/download.yaml.
        from nanometa_live.viewmodels import watchlist as watchlist_view

        now = watchlist_view._now()
        text = watchlist_view.active_watchlist_yaml(get_watchlist_manager(), now)
        return dict(content=text,
                    filename=watchlist_view.download_filename(now))

    # -----------------------------------------------------------------
    # Delete custom watchlist
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("watchlist-tab-state", "data", allow_duplicate=True),
            Output("watchlist-upload-feedback", "children", allow_duplicate=True),
        ],
        Input({"type": "watchlist-file-delete", "index": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def handle_delete_watchlist(n_clicks_list):
        """Delete a custom (user) watchlist through the watchlist service
        (``delete_list``): the list is switched off in the state file, its
        file is deleted and its entries leave the manager. A built-in list,
        or one of the project's own folder, is refused with the service's
        sentence."""
        if not n_clicks_list or not any(n_clicks_list):
            raise PreventUpdate

        triggered = ctx.triggered_id
        if not isinstance(triggered, dict):
            raise PreventUpdate

        watchlist_id = triggered.get("index", "")
        if not watchlist_id:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return no_update, refusal_alert(refused)

        service = get_watchlist_service()
        if service is None:
            return no_update, dbc.Alert(NO_SERVICE_SENTENCE, color="warning",
                                        duration=5000)
        before = service.version
        outcome = service.delete_list(watchlist_id)
        # A list switched off whose file could not be deleted is a change
        # (the version moved) stated under its own title
        # (``file_not_removed``): the views are drawn again.
        state = (tab_state(f"delete-{watchlist_id}")
                 if outcome.version != before else no_update)
        if outcome.code == FILE_NOT_REMOVED:
            return state, dbc.Alert([html.Strong(f"{FILE_NOT_REMOVED_TITLE}: "),
                                     outcome.sentence], color="warning",
                                    duration=8000)
        if not outcome.ok:
            return state, dbc.Alert(outcome.sentence, color="warning",
                                    duration=8000)
        return (
            state,
            dbc.Alert([
                html.I(className="bi bi-trash me-2"),
                outcome.sentence,
            ], color="info", duration=5000),
        )

    logger.info("Watchlist tab callbacks registered")
