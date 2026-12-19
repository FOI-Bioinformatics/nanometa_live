"""
Watchlist Tab Layout for Nanometa Live.

Provides a dedicated tab for managing species watchlists with:
- Statistics overview and taxonomy mode selector
- Watchlist file management (enable/disable builtin/user/project)
- Pathogens table with inline editing
- API validation controls (manual button)
- Add custom species with API lookup
"""

import logging
from typing import Any, Dict, List, Optional

from dash import html, dcc
import dash_bootstrap_components as dbc

from nanometa_live.app.utils.threat_display import threat_badge
from nanometa_live.core.config.pathogen_loader import default_alert_threshold
from nanometa_live.core.watchlist.watchlist_manager import ORGANISM_TYPES


def _organism_type_options(include_blank: bool = True) -> List[Dict[str, str]]:
    """Build dbc.Select options for the organism_type field.

    Reuses ORGANISM_TYPES so the form choices cannot drift from validation.
    """
    options: List[Dict[str, str]] = []
    if include_blank:
        options.append({"label": "Unspecified", "value": ""})
    options.extend({"label": t.capitalize(), "value": t} for t in ORGANISM_TYPES)
    return options

logger = logging.getLogger(__name__)

# NOTE: the old top-level ``create_watchlist_layout()`` was retired when the
# Watchlist and Preparation tabs were merged. The section builders below
# (``_create_stats_bar`` etc.) are now composed by
# ``watchlist_preparation_layout.create_watchlist_preparation_layout()``.


# =============================================================================
# NEW SIMPLIFIED LAYOUT FUNCTIONS
# =============================================================================

def _create_stats_bar() -> dbc.Card:
    """
    Create a compact statistics bar.

    Shows: Total | Active | Validated | Critical/High counts
    Taxonomy mode moved to Configuration tab.
    """
    return dbc.Card([
        dbc.CardBody([
            dbc.Row([
                # Total count
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-list-ul me-2 text-primary",
                               style={"fontSize": "1.1rem"}),
                        html.Span(
                            "0",
                            id="watchlist-stat-total",
                            className="h4 mb-0 text-primary"
                        ),
                        html.Small(" total", className="text-muted ms-1"),
                    ], className="d-flex align-items-baseline"),
                ], width="auto", className="me-4"),

                # Active count
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-check-circle me-2 text-success",
                               style={"fontSize": "1.1rem"}),
                        html.Span(
                            "0",
                            id="watchlist-stat-active",
                            className="h4 mb-0 text-success"
                        ),
                        html.Small(" active", className="text-muted ms-1"),
                    ], className="d-flex align-items-baseline"),
                ], width="auto", className="me-4"),

                # Validated count
                # Public-taxonomy name lookups. Muted, and worded as what it
                # is: "validated" beside the active count read as a readiness
                # figure, when it says nothing about whether an organism is in
                # the loaded database (2026-08-19 audit).
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-patch-check me-2 text-muted",
                               style={"fontSize": "1.1rem"}),
                        html.Span(
                            "0",
                            id="watchlist-stat-validated",
                            className="h4 mb-0 text-muted"
                        ),
                        html.Small(" name-checked", className="text-muted ms-1",
                                   id="watchlist-stat-validated-label"),
                        dbc.Tooltip(
                            "Names looked up in public taxonomy services "
                            "(optional, needs network). Not a measure of "
                            "detectability -- scan the database for that.",
                            target="watchlist-stat-validated-label",
                            placement="bottom",
                        ),
                    ], className="d-flex align-items-baseline"),
                ], width="auto", className="me-4"),

                # Threat level badges. All four levels are counted -- showing
                # only critical/high made moderate/low entries invisible in
                # the summary (2026-08-17 reaudit). Hover explains each level.
                dbc.Col([
                    dbc.Badge(
                        "Critical: 0",
                        id="watchlist-stat-critical",
                        color="danger",
                        title="Select agents and BSL-3+ pathogens - immediate action on detection",
                        className="me-2"
                    ),
                    dbc.Badge(
                        "High: 0",
                        id="watchlist-stat-high",
                        color="warning",
                        title="High-risk pathogens - prompt review on detection",
                        className="me-2"
                    ),
                    dbc.Badge(
                        "Moderate: 0",
                        id="watchlist-stat-moderate",
                        color="secondary",
                        title="Common clinical or environmental pathogens - monitor in context",
                        className="me-2"
                    ),
                    dbc.Badge(
                        "Low: 0",
                        id="watchlist-stat-low",
                        color="secondary",
                        title="Low-virulence or commensal organisms - logged for completeness",
                    ),
                ], width="auto", className="me-4"),

                # Spacer
                dbc.Col([], className="flex-grow-1"),

                # API options for validation lookups
                dbc.Col([
                    html.Span([
                        html.Small("Databases: ", className="text-muted me-1"),
                        dbc.Checklist(
                            id="watchlist-api-options",
                            options=[
                                {"label": "NCBI", "value": "ncbi"},
                                {"label": "GTDB", "value": "gtdb"},
                            ],
                            value=["ncbi", "gtdb"],
                            inline=True,
                            className="small d-inline-flex",
                            inputClassName="me-1",
                            labelClassName="me-2 small",
                            persistence=True,
                            persistence_type="session",
                        ),
                    ], title="Select which taxonomy databases to query when validating species names",
                       className="d-flex align-items-center"),
                ], width="auto", className="me-2 d-flex align-items-center"),

                # Validation controls
                dbc.Col([
                    html.Div([
                        dbc.Button(
                            [html.I(className="bi bi-check2-all me-1"), "Verify Taxonomy IDs"],
                            id="watchlist-validate-all-btn",
                            color="primary",
                            size="sm",
                            n_clicks=0,
                        ),
                        dbc.Tooltip(
                            "Verify that species names and taxonomy IDs are valid "
                            "in NCBI/GTDB databases",
                            target="watchlist-validate-all-btn",
                            placement="bottom",
                        ),
                    ]),
                ], width="auto", className="d-flex align-items-center"),
            ], align="center", className="g-0"),
        ], className="py-2"),
    ], className="mb-3 watchlist-stats-bar")


def _create_quick_start_section() -> dbc.Card:
    """
    Create a prominent quick-start card with watchlist presets.

    Elevated from the collapsed Watchlist Files section so that users
    see it immediately. Each button has a short description.
    """
    preset_groups = [
        {
            "id": "quick-start-clinical",
            "icon": "bi bi-hospital",
            "label": "Clinical Pathogens",
            "desc": "Common hospital infections",
            "color": "primary",
        },
        {
            "id": "quick-start-foodborne",
            "icon": "bi bi-cup-straw",
            "label": "Food Safety",
            "desc": "Foodborne illness organisms",
            "color": "warning",
        },
        {
            "id": "quick-start-water",
            "icon": "bi bi-droplet",
            "label": "Drinking Water",
            "desc": "WHO water quality targets",
            "color": "info",
        },
        {
            "id": "quick-start-respiratory",
            "icon": "bi bi-lungs",
            "label": "Respiratory",
            "desc": "Airborne and respiratory pathogens",
            "color": "secondary",
        },
        {
            "id": "quick-start-cdc",
            "icon": "bi bi-shield-shaded",
            "label": "Select Agents",
            "desc": "CDC/USDA regulated agents",
            "color": "danger",
        },
        {
            "id": "quick-start-who",
            "icon": "bi bi-globe",
            "label": "WHO Priority",
            "desc": "WHO priority pathogens list",
            "color": "dark",
        },
        {
            "id": "quick-start-nosocomial",
            "icon": "bi bi-building",
            "label": "Nosocomial",
            "desc": "Hospital-acquired (ESKAPE)",
            "color": "danger",
        },
        {
            "id": "quick-start-wastewater",
            "icon": "bi bi-moisture",
            "label": "Wastewater",
            "desc": "Wastewater surveillance panel",
            "color": "info",
        },
        {
            "id": "quick-start-zoonotic",
            "icon": "bi bi-bug",
            "label": "Zoonotic",
            "desc": "Animal-to-human pathogens",
            "color": "success",
        },
    ]

    preset_cols = []
    for p in preset_groups:
        preset_cols.append(
            dbc.Col([
                dbc.Button(
                    [
                        html.I(className=f"{p['icon']} me-1"),
                        html.Span(p["label"], className="d-block small fw-bold"),
                    ],
                    id=p["id"],
                    size="sm",
                    color=p["color"],
                    outline=True,
                    n_clicks=0,
                    className="w-100 py-2",
                    title=p["desc"],
                ),
                html.Small(p["desc"], className="text-muted d-block text-center",
                           style={"fontSize": "0.7rem", "lineHeight": "1.2", "marginTop": "2px"}),
            ], xs=6, sm=4, md=3, lg=2, xl=True, className="mb-2 px-1")
        )

    return dbc.Card([
        dbc.CardHeader([
            html.Div([
                html.I(className="bi bi-lightning-fill me-2 text-warning",
                       style={"fontSize": "1.1rem"}),
                html.H6("Quick Start -- Select a Watchlist", className="mb-0 d-inline"),
            ], className="d-flex align-items-center"),
        ]),
        dbc.CardBody([
            html.P(
                "Click a button to enable or disable a pre-built watchlist. "
                "Active lists are shown with a solid background.",
                className="text-muted small mb-2",
            ),
            dbc.Row(preset_cols, className="g-1"),
            html.Div(id="quick-start-feedback", className="mt-2 small"),
        ]),
    ], className="mb-3",
       style={"borderLeft": "4px solid var(--bs-warning)"})


def _create_pathogens_table_section() -> dbc.Card:
    """
    Create the pathogens table section.

    This is the main interaction area showing all pathogens from enabled
    watchlists with search, bulk actions, and status indicators.
    """
    return dbc.Card([
        dbc.CardHeader([
            dbc.Row([
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-shield-exclamation me-2",
                               style={"fontSize": "1.1rem"}),
                        html.H6("Monitored Pathogens", className="mb-0 d-inline"),
                        dbc.Badge(
                            id="watchlist-pathogen-count",
                            color="primary",
                            className="ms-2",
                            style={"display": "none"},
                        ),
                    ], className="d-flex align-items-center"),
                ], width=4),
                dbc.Col([
                    dbc.InputGroup([
                        dbc.InputGroupText(html.I(className="bi bi-search")),
                        dbc.Input(
                            id="watchlist-search-input",
                            type="text",
                            placeholder="Search by name, taxid, or category...",
                            debounce=True,
                        ),
                    ], size="sm"),
                ], width=4),
                dbc.Col([
                    html.Small("Bulk:", className="text-muted me-2 align-self-center"),
                    dbc.ButtonGroup([
                        dbc.Button(
                            [html.I(className="bi bi-toggle-on me-1"), "Enable All"],
                            id="watchlist-enable-all-btn",
                            size="sm",
                            color="success",
                            outline=True,
                            n_clicks=0,
                            title="Enable all listed organisms (may take a moment with large lists)",
                        ),
                        dbc.Button(
                            [html.I(className="bi bi-toggle-off me-1"), "Disable All"],
                            id="watchlist-disable-all-btn",
                            size="sm",
                            color="secondary",
                            outline=True,
                            n_clicks=0,
                            title="Disable all listed organisms",
                        ),
                    ], size="sm"),
                ], width=4, className="text-end"),
            ], align="center"),
        ]),
        dbc.CardBody([
            # Table header with tooltip explanations
            html.Div([
                dbc.Row([
                    dbc.Col(html.Small("Organism", className="fw-bold"), width=3),
                    dbc.Col([
                        html.Small("Risk", className="fw-bold"),
                        html.I(className="bi bi-info-circle text-muted ms-1",
                               id="risk-header-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Threat level of the organism. Critical: select "
                            "agents and BSL-3+ pathogens - immediate action "
                            "on detection. High risk: prompt review. "
                            "Moderate: monitor in context. Low: logged for "
                            "completeness. Hover any badge for the full "
                            "meaning.",
                            target="risk-header-info",
                            placement="top",
                        ),
                    ], width=1),
                    dbc.Col([
                        html.Small("Safety", className="fw-bold"),
                        html.I(className="bi bi-info-circle text-muted ms-1",
                               id="bsl-header-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Biosafety containment level required for handling "
                            "this organism (BSL-1 = low risk, BSL-4 = highest risk)",
                            target="bsl-header-info",
                            placement="top",
                        ),
                    ], width=1),
                    # "In Database" comes FIRST because it answers the
                    # operational question -- can this organism be detected in
                    # the loaded Kraken2 database? The public-taxonomy check
                    # beside it answers a different question entirely and used
                    # to be the more prominent of the two (2026-08-19 audit).
                    dbc.Col([
                        html.Small("In Database", className="fw-bold"),
                        html.I(className="bi bi-info-circle text-muted ms-1",
                               id="dbmatch-header-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Whether this organism was found in the species "
                            "identification database -- this is what decides "
                            "if it can be detected in a run. If 'Not Scanned', "
                            "click 'Scan Database' in the 'Verify Watchlist "
                            "Against Database' card on this tab.",
                            target="dbmatch-header-info",
                            placement="top",
                        ),
                    ], width=2),
                    dbc.Col([
                        html.Small("Name check", className="fw-bold text-muted"),
                        html.I(className="bi bi-info-circle text-muted ms-1",
                               id="validated-header-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Optional: whether this organism's name was looked "
                            "up in public taxonomy services (NCBI/GTDB). It "
                            "records naming only -- it does NOT mean the "
                            "organism is present in your database or "
                            "detectable in a run; see 'In Database' for that. "
                            "Requires network access, so it stays blank on an "
                            "offline machine.",
                            target="validated-header-info",
                            placement="top",
                        ),
                    ], width=1),
                    dbc.Col([
                        html.Small("Genome/BLAST", className="fw-bold"),
                        html.I(className="bi bi-info-circle text-muted ms-1",
                               id="genome-header-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Reference genome status. Genomes are used for "
                            "confirmation testing. Download them in the 'Prepare "
                            "for Analysis' section on this tab.",
                            target="genome-header-info",
                            placement="top",
                        ),
                    ], width=1),
                    dbc.Col(html.Small("Actions", className="fw-bold"), width=3),
                ], className="py-2 bg-light border-bottom watchlist-table-header"),
            ]),

            # Table body (populated by callback, one page at a time)
            html.Div(
                id="watchlist-pathogens-table",
                style={"maxHeight": "400px", "overflowY": "auto"}
            ),
            # Server-side pagination: a large watchlist (129+ entries at
            # ~34 components per row) must not land in the DOM whole.
            dbc.Pagination(
                id="watchlist-table-pagination",
                active_page=1,
                max_value=1,
                size="sm",
                fully_expanded=False,
                first_last=True,
                previous_next=True,
                className="mt-2 justify-content-center",
            ),
        ]),
    ], className="mb-3")


def _create_collapsible_watchlist_files() -> dbc.Accordion:
    """
    Create collapsible watchlist files section with quick-start presets.

    Combines watchlist file management with quick-start buttons.
    """
    return dbc.Accordion([
        dbc.AccordionItem([
            # Watchlist files
            dbc.Row([
                dbc.Col([
                    html.H6("Built-in", className="text-muted mb-2"),
                    html.Div(id="watchlist-builtin-list"),
                ], md=6),
                dbc.Col([
                    html.H6("Custom", className="text-muted mb-2"),
                    html.Div(id="watchlist-custom-list"),
                    dcc.Upload(
                        id="watchlist-upload",
                        children=html.Div([
                            html.I(className="bi bi-upload me-1"),
                            "Import YAML Watchlist"
                        ]),
                        style={
                            "border": "1px dashed var(--bs-secondary)",
                            "borderRadius": "4px",
                            "padding": "6px 12px",
                            "textAlign": "center",
                            "cursor": "pointer",
                            "marginTop": "8px",
                            "fontSize": "0.85rem",
                        },
                        multiple=False,
                        accept=".yaml,.yml",
                    ),
                    # Export the live selection as a shareable YAML file.
                    # Species added one at a time via "Add custom species"
                    # live only in the session; without this there is no way
                    # to turn a curated list into a file.
                    dbc.Button(
                        [
                            html.I(className="bi bi-download me-1"),
                            "Download as YAML",
                        ],
                        id="watchlist-download-btn",
                        color="secondary",
                        outline=True,
                        size="sm",
                        className="mt-2 w-100",
                    ),
                    dcc.Download(id="watchlist-download"),
                    html.Div(id="watchlist-upload-feedback", className="mt-1 small"),
                    # Holds a collided upload (contents + filename) while the
                    # operator decides whether to replace the existing file.
                    dcc.Store(id="watchlist-upload-pending", data=None),
                    # Worker/Store/finalize handoff for the background
                    # import: handle_upload writes the request,
                    # import_watchlist_worker (background) does the file
                    # I/O and writes the result, finalize_watchlist_import
                    # (main process) applies the session side effects. The
                    # request Stores hold no ``data``: given None they write
                    # it when they mount, and the worker starts.
                    dcc.Store(id="watchlist-import-request"),
                    dcc.Store(id="watchlist-import-result", data=None),
                    # Same split for API validation: request_validation
                    # (main process) admits only a genuine click, so the
                    # background worker -- whose running= clause opens the
                    # progress modal the moment it is dispatched -- never
                    # spawns for the component-add fire that a freshly
                    # rendered table sends its ALL-pattern row buttons.
                    dcc.Store(id="watchlist-validate-request"),
                    # Help text for custom watchlists
                    html.Details([
                        html.Summary(
                            html.Small("How to create a custom watchlist", className="text-muted"),
                            className="mt-2",
                            style={"cursor": "pointer"},
                        ),
                        html.Div([
                            html.P([
                                "Uploaded watchlists appear here alongside built-in lists "
                                "and can be enabled, expanded, and toggled in the same way."
                            ], className="small text-muted mb-2"),
                            html.P([
                                "Custom YAML files are saved to the watchlist "
                                "directory of this installation (",
                                html.Code("<data-dir>/watchlists/"),
                                ", by default ",
                                html.Code("~/.nanometa/watchlists/"),
                                ") and persist across sessions.",
                            ], className="small text-muted mb-2"),
                            html.P([
                                "To start from the current selection instead, "
                                "use ", html.Strong("Download as YAML"),
                                " and edit the file.",
                            ], className="small text-muted mb-2"),
                            html.P("Expected YAML format:", className="small fw-bold mb-1"),
                            html.Pre(
                                'version: "2.0"\n'
                                'taxonomy_support: ["ncbi", "gtdb"]\n'
                                "metadata:\n"
                                '  name: "My Watchlist"\n'
                                '  description: "Custom pathogens"\n'
                                "pathogens:\n"
                                '  - name: "Listeria monocytogenes"\n'
                                "    taxid_ncbi: 1639\n"
                                '    threat_level: "critical"\n'
                                "    bsl_level: 2\n"
                                "    alert_threshold: 5\n"
                                '  - name: "Salmonella enterica"\n'
                                "    taxid_ncbi: 28901\n"
                                '    threat_level: "high"\n'
                                "    alert_threshold: 10",
                                className="small bg-light p-2 rounded",
                                style={"fontSize": "0.75rem", "whiteSpace": "pre-wrap"},
                            ),
                            html.P([
                                "Optional fields per pathogen: ",
                                html.Code("names_alt"), ", ",
                                html.Code("common_name"), ", ",
                                html.Code("category"), ", ",
                                html.Code("action_required"), ", ",
                                html.Code("notes"), ".",
                            ], className="small text-muted mb-0"),
                        ], className="mt-1"),
                    ]),
                ], md=6),
            ]),
        ], title="Watchlist Files", item_id="watchlist-files"),
    ], id="watchlist-files-accordion", start_collapsed=True, className="mb-3")


def _create_collapsible_add_species() -> dbc.Accordion:
    """
    Create collapsible add custom species section.

    Provides API lookup and manual entry for adding species to watchlist.
    """
    return dbc.Accordion([
        dbc.AccordionItem([
            html.P([
                "Add individual species to the active watchlist. Use ",
                html.Strong("Lookup"),
                " to verify the name against NCBI/GTDB before adding. ",
                "To import many species at once, use ",
                html.Strong("Import YAML Watchlist"),
                " in the Watchlist Files section above.",
            ], className="small text-muted mb-3"),
            dbc.Row([
                dbc.Col([
                    dbc.Label("Species Name", className="small"),
                    dbc.Input(
                        id="watchlist-add-name",
                        type="text",
                        placeholder="e.g., Bacillus anthracis",
                        size="sm",
                    ),
                ], md=4),
                dbc.Col([
                    dbc.Label([
                        "Taxonomy ID ",
                        html.I(className="bi bi-info-circle text-muted",
                               id="add-taxid-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Optional numeric identifier from the NCBI taxonomy database. "
                            "If unsure, leave blank and use the Lookup button.",
                            target="add-taxid-info",
                        ),
                    ], className="small"),
                    dbc.Input(
                        id="watchlist-add-taxid",
                        type="number",
                        placeholder="e.g. 1639",
                        size="sm",
                    ),
                ], md=2),
                dbc.Col([
                    dbc.Label([
                        "DB taxid ",
                        html.I(className="bi bi-info-circle text-muted",
                               id="add-dbtaxid-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Optional. The organism's taxid in your Kraken2 database. "
                            "GTDB / custom databases assign their own integers, "
                            "unrelated to NCBI. Set this when the database taxid "
                            "differs from the NCBI taxid so detection and validation "
                            "filter correctly without running Scan Database.",
                            target="add-dbtaxid-info",
                        ),
                    ], className="small"),
                    dbc.Input(
                        id="watchlist-add-db-taxid",
                        type="number",
                        placeholder="optional",
                        size="sm",
                    ),
                ], md=2),
                dbc.Col([
                    dbc.Label("Threat Level", className="small"),
                    dbc.Select(
                        id="watchlist-add-threat",
                        options=[
                            {"label": "Critical", "value": "critical"},
                            {"label": "High", "value": "high"},
                            {"label": "Moderate", "value": "moderate"},
                            {"label": "Low", "value": "low"},
                        ],
                        value="moderate",
                        size="sm",
                    ),
                ], md=2),
                dbc.Col([
                    dbc.Label("Threshold", className="small"),
                    dbc.Input(
                        id="watchlist-add-threshold",
                        type="number",
                        value=10,
                        # No min: the browser drops a value below it and the
                        # server applied the default silently; the Add
                        # callback refuses it with a message instead.
                        size="sm",
                    ),
                ], md=2),
                dbc.Col([
                    dbc.Label(" ", className="small d-block"),
                    dbc.ButtonGroup([
                        dbc.Button(
                            [html.I(className="bi bi-search me-1"), "Lookup"],
                            id="watchlist-lookup-btn",
                            color="info",
                            outline=True,
                            size="sm",
                        ),
                        dbc.Button(
                            [html.I(className="bi bi-plus-lg me-1"), "Add"],
                            id="watchlist-add-btn",
                            color="success",
                            size="sm",
                        ),
                    ], size="sm"),
                ], md=2),
            ]),
            dbc.Row([
                dbc.Col([
                    dbc.Label("Organism Type", className="small"),
                    dbc.Select(
                        id="watchlist-add-organism-type",
                        options=_organism_type_options(),
                        value="",
                        size="sm",
                    ),
                ], md=3),
                dbc.Col([
                    dbc.Label([
                        "Annotation ",
                        html.I(className="bi bi-info-circle text-muted",
                               id="add-annotation-info",
                               style={"fontSize": "0.7rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Optional short note shown next to the species name "
                            "wherever it appears (for example, the toxin a "
                            "producer secretes).",
                            target="add-annotation-info",
                        ),
                    ], className="small"),
                    dbc.Input(
                        id="watchlist-add-annotation",
                        type="text",
                        placeholder="e.g., produces enterotoxin B",
                        size="sm",
                    ),
                ], md=9),
            ], className="mt-2"),

            # API lookup results
            html.Div([
                html.Hr(className="my-2"),
                html.Div(id="watchlist-lookup-results"),
            ], id="watchlist-lookup-section", style={"display": "none"}),

            # Feedback
            html.Div(id="watchlist-add-feedback", className="mt-2 small"),
        ], title=html.Span([
            "Add Custom Species",
            html.Small(
                "  -  add one organism by name/taxid, or import a YAML list",
                className="text-muted ms-2",
            ),
        ]), item_id="add-species"),
    ], id="add-species-accordion", start_collapsed=True, className="mb-3")



# NOTE: Genome download section, genome/BLAST modals, and rescan progress modal
# have been moved to preparation_layout.py as part of the Setup tab reorganization.


# =============================================================================
# MODALS AND HELPER FUNCTIONS
# =============================================================================

def _create_entry_edit_modal() -> dbc.Modal:
    """Create the entry edit modal."""
    return dbc.Modal([
        dbc.ModalHeader([
            dbc.ModalTitle("Edit Pathogen Entry", id="watchlist-edit-modal-title"),
        ]),
        dbc.ModalBody([
            # The entry's stable id and the values the dialog opened with;
            # Save sends both (plan 4d, decision 4).
            dcc.Store(id="watchlist-edit-opened", data=None),

            # Taxonomy IDs section (read-only info)
            dbc.Card([
                dbc.CardBody([
                    dbc.Row([
                        dbc.Col([
                            html.Small("Reference ID", className="text-muted d-block"),
                            html.Code(id="watchlist-edit-ncbi-taxid", children="-"),
                        ], width=4),
                        dbc.Col([
                            html.Small("Database ID", className="text-muted d-block"),
                            html.Code(id="watchlist-edit-kraken-taxid", children="-"),
                        ], width=4),
                        dbc.Col([
                            html.Small("Name in Database", className="text-muted d-block"),
                            html.Span(
                                id="watchlist-edit-kraken-name",
                                children="-",
                                className="small fst-italic",
                            ),
                        ], width=4),
                    ]),
                ], className="py-2"),
            ], className="mb-3 bg-light"),

            dbc.Row([
                dbc.Col([
                    dbc.Label("Scientific Name"),
                    dbc.Input(
                        id="watchlist-edit-name",
                        type="text",
                        disabled=True,
                    ),
                ], width=4),
                dbc.Col([
                    dbc.Label("Common Name"),
                    dbc.Input(
                        id="watchlist-edit-common",
                        type="text",
                    ),
                ], width=4),
                dbc.Col([
                    dbc.Label("Organism Type"),
                    dbc.Select(
                        id="watchlist-edit-organism-type",
                        options=_organism_type_options(),
                    ),
                ], width=4),
            ], className="mb-3"),

            dbc.Row([
                dbc.Col([
                    dbc.Label("Threat Level"),
                    dbc.Select(
                        id="watchlist-edit-threat",
                        options=[
                            {"label": "Critical", "value": "critical"},
                            {"label": "High", "value": "high"},
                            {"label": "Moderate", "value": "moderate"},
                            {"label": "Low", "value": "low"},
                        ],
                    ),
                ], width=3),
                dbc.Col([
                    dbc.Label([
                        "Safety Level ",
                        html.I(className="bi bi-info-circle text-muted",
                               id="edit-bsl-info",
                               style={"fontSize": "0.8rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Biosafety containment level. BSL-1 = minimal risk, "
                            "BSL-4 = highest risk (e.g. Ebola). Determines lab "
                            "handling procedures.",
                            target="edit-bsl-info",
                        ),
                    ]),
                    dbc.Select(
                        id="watchlist-edit-bsl",
                        options=[
                            {"label": "Not specified", "value": ""},
                            {"label": "BSL-1 (Minimal risk)", "value": "1"},
                            {"label": "BSL-2 (Moderate risk)", "value": "2"},
                            {"label": "BSL-3 (High risk)", "value": "3"},
                            {"label": "BSL-4 (Extreme risk)", "value": "4"},
                        ],
                    ),
                ], width=3),
                dbc.Col([
                    dbc.Label("Alert Threshold"),
                    dbc.Input(
                        id="watchlist-edit-threshold",
                        type="number",
                        min=1,
                    ),
                ], width=3),
                dbc.Col([
                    dbc.Label("Enabled"),
                    dbc.Switch(
                        id="watchlist-edit-enabled",
                        value=True,
                        className="mt-2",
                    ),
                ], width=3),
            ], className="mb-3"),

            dbc.Row([
                dbc.Col([
                    dbc.Label([
                        "Annotation ",
                        html.I(className="bi bi-info-circle text-muted",
                               id="edit-annotation-info",
                               style={"fontSize": "0.8rem", "cursor": "help"}),
                        dbc.Tooltip(
                            "Short note shown next to the species name wherever "
                            "it appears (for example, the toxin a producer "
                            "secretes). Use Notes for longer context.",
                            target="edit-annotation-info",
                        ),
                    ]),
                    dbc.Input(
                        id="watchlist-edit-annotation",
                        type="text",
                        placeholder="e.g., produces enterotoxin B",
                    ),
                ]),
            ], className="mb-3"),

            dbc.Row([
                dbc.Col([
                    dbc.Label("Notes"),
                    dbc.Textarea(
                        id="watchlist-edit-notes",
                        rows=2,
                    ),
                ]),
            ]),
            # Why a Save was not made (the entry changed since the dialog
            # opened, a value refused, the state file not written).
            html.Div(id="watchlist-edit-feedback"),
        ]),
        dbc.ModalFooter([
            dbc.Button(
                "Save",
                id="watchlist-edit-save-btn",
                color="primary",
                n_clicks=0,
            ),
            dbc.Button(
                "Cancel",
                id="watchlist-edit-cancel-btn",
                color="secondary",
                n_clicks=0,
            ),
        ]),
    ], id="watchlist-edit-modal", size="lg")


def _create_startup_note() -> dbc.Alert:
    """What the watchlist service found at boot (an unreadable or recovered
    state file, missing lists, records naming no organism), shown until the
    operator dismisses it (ruling G of plan 4d)."""
    return dbc.Alert([
        html.Div([
            html.I(className="bi bi-exclamation-triangle-fill me-2"),
            html.Strong("Watchlist state file: "),
            html.Span(id="watchlist-startup-note-text"),
        ]),
        html.Div(id="watchlist-startup-note-feedback"),
        dbc.Button("Dismiss", id="watchlist-startup-note-dismiss", size="sm",
                   color="warning", outline=True, className="mt-2", n_clicks=0),
    ], id="watchlist-startup-note", color="warning", is_open=False,
        className="mb-3")


def _create_remove_custom_modal() -> dbc.Modal:
    """Confirmation dialog for removing a custom species (plan 4d, D6)."""
    return dbc.Modal([
        dcc.Store(id="watchlist-remove-target", data=None),
        dbc.ModalHeader([
            dbc.ModalTitle([
                html.I(className="bi bi-exclamation-triangle-fill text-danger me-2"),
                "Remove Custom Species",
            ]),
        ]),
        dbc.ModalBody([
            html.P([
                "This removes ",
                html.Strong(id="watchlist-remove-name"),
                " from the watchlist. It is no longer screened, and its "
                "settings are not kept.",
            ], className="mb-2"),
            html.P(
                "Entries of a watchlist file cannot be removed; they can be "
                "switched off.",
                className="text-muted mb-0",
            ),
        ]),
        dbc.ModalFooter([
            dbc.Button(
                "Cancel",
                id="watchlist-remove-cancel-btn",
                color="secondary",
                n_clicks=0,
            ),
            dbc.Button(
                [html.I(className="bi bi-trash me-1"), "Remove"],
                id="watchlist-remove-confirm-btn",
                color="danger",
                n_clicks=0,
            ),
        ]),
    ], id="watchlist-remove-modal", centered=True, is_open=False)


def _create_api_details_modal() -> dbc.Modal:
    """Create the API details modal."""
    return dbc.Modal([
        dbc.ModalHeader([
            dbc.ModalTitle("Validation Details", id="watchlist-api-modal-title"),
        ]),
        dbc.ModalBody([
            html.Div(id="watchlist-api-modal-content"),
        ]),
        dbc.ModalFooter([
            dbc.Button(
                "Close",
                id="watchlist-api-modal-close-btn",
                color="secondary",
            ),
        ]),
    ], id="watchlist-api-modal", size="lg")


def _create_validation_progress_modal() -> dbc.Modal:
    """Create the validation progress modal."""
    return dbc.Modal([
        dbc.ModalHeader([
            dbc.ModalTitle("Validating Entries"),
        ]),
        dbc.ModalBody([
            html.Div([
                html.P(id="watchlist-progress-text", children="Validating..."),
                dbc.Progress(
                    id="watchlist-progress-bar",
                    value=0,
                    striped=True,
                    animated=True,
                    className="mb-3",
                ),
                html.Small(
                    id="watchlist-progress-detail",
                    className="text-muted",
                ),
            ]),
        ]),
    ], id="watchlist-progress-modal", centered=True, backdrop="static")




# Helper functions for creating table rows (used by callbacks)

def create_pathogen_row(
    entry: Dict[str, Any],
    index: int,
    mapping_info: Optional[Dict[str, Any]] = None,
    genome_info: Optional[Dict[str, Any]] = None
) -> html.Div:
    """
    Create a single pathogen row for the table.

    Args:
        entry: Entry dict from WatchlistManager.get_entries_with_toggle_state()
        index: Row index for styling
        mapping_info: Optional dict with Kraken2 mapping status
            - confidence: "exact", "fuzzy", "manual", "unmapped", or "unknown"
            - db_taxid: Mapped database taxid (if available)
            - match_score: Similarity score 0.0-1.0
        genome_info: Optional dict with genome status
            - has_genome: True if genome is downloaded
            - has_blast_db: True if BLAST database exists

    Returns:
        html.Div containing the row
    """
    taxid = entry.get("taxid", 0) or 0
    # Pattern-matching ids carry the manager's STORAGE key, not the NCBI
    # taxid: a fork pair (two db nodes, one NCBI taxid) rendered duplicate
    # ids and every row action addressed whichever entry owned the key.
    # ``taxid`` stays the NCBI id for display and reference links only.
    row_key = entry.get("manager_key") or taxid
    name = entry.get("name") or "Unknown"
    common_name = entry.get("common_name") or ""
    organism_type = entry.get("organism_type") or ""
    annotation = entry.get("annotation") or ""
    threat_level = entry.get("threat_level") or "moderate"
    bsl = entry.get("bsl_level")
    enabled = entry.get("enabled", True)
    validated = entry.get("validated", False)


    # Kraken2 mapping status badge
    mapping_config = {
        "exact": {"color": "success", "icon": "bi-check-circle-fill", "label": "Exact"},
        "fuzzy": {"color": "info", "icon": "bi-dash-circle-fill", "label": "Fuzzy"},
        "manual": {"color": "warning", "icon": "bi-pencil-fill", "label": "Manual"},
        "partial": {"color": "warning", "icon": "bi-question-circle-fill", "label": "Partial"},
        "unmapped": {"color": "danger", "icon": "bi-x-circle-fill", "label": "Not Found"},
        "unknown": {"color": "light", "icon": "bi-dash-lg", "label": "Not Scanned"},
    }

    # Get mapping status and Kraken taxid
    confidence = "unknown"
    db_taxid = None
    db_name = ""
    match_method = ""
    if mapping_info:
        confidence = mapping_info.get("confidence", "unknown")
        db_taxid = mapping_info.get("db_taxid")
        db_name = mapping_info.get("db_name", "")
        match_method = mapping_info.get("match_method", "")
    config = mapping_config.get(confidence, mapping_config["unknown"])
    # Operator-declared db_taxid states are shown as such: "Manual" here
    # means the operator set the node, and a declared node that does not
    # exist in this database build is a distinct warning, not a generic
    # "Not Found" (2026-08-17 reaudit, G1).
    if match_method == "operator_db_taxid":
        config = {"color": "warning", "icon": "bi-pencil-fill",
                  "label": "Operator-set"}
    elif match_method == "operator_db_taxid_absent":
        config = {"color": "danger", "icon": "bi-exclamation-triangle-fill",
                  "label": "Declared, absent"}

    # Row styling
    row_class = "py-2 border-bottom"
    if not enabled:
        row_class += " text-muted"

    # Genome status
    has_genome = False
    has_blast_db = False
    if genome_info:
        has_genome = genome_info.get("has_genome", False)
        has_blast_db = genome_info.get("has_blast_db", False)

    return html.Div([
        dbc.Row([
            # Name
            dbc.Col([
                html.Div([
                    html.Span(
                        name,
                        className="fw-bold" + (" text-decoration-line-through" if not enabled else ""),
                    ),
                    html.Small(
                        f" ({common_name})" if common_name else "",
                        className="text-muted",
                    ),
                    dbc.Badge(
                        organism_type.capitalize(),
                        color="light",
                        text_color="dark",
                        className="ms-2 border",
                    ) if organism_type else "",
                ]),
                html.Small(
                    annotation,
                    className="text-info fst-italic d-block",
                ) if annotation else "",
                html.Small(f"ID: {taxid}", className="text-muted",
                           title="NCBI Taxonomy identifier"),
            ], width=3),

            # Threat level (shared source of truth; hover shows the meaning)
            dbc.Col([
                threat_badge(threat_level),
            ], width=1),

            # BSL
            dbc.Col([
                dbc.Badge(
                    f"BSL-{bsl}" if bsl else "N/A",
                    color="dark",
                    className="border",
                ),
            ], width=1),

            # Kraken2 Match status with DB info. Ordered BEFORE the
            # public-taxonomy name check: this is the column that says whether
            # the organism can be detected at all.
            dbc.Col([
                html.Div([
                    # Display only: the badge is text, not a control (D11).
                    dbc.Badge(
                        [
                            html.I(className=f"bi {config['icon']} me-1"),
                            config["label"],
                        ],
                        color=config["color"],
                        className="kraken2-match-badge",
                        title="Kraken2 mapping status",
                    ),
                    # Show Kraken2 DB name and taxid below the badge
                    html.Div([
                        html.Small(
                            db_name[:30] + "..." if db_name and len(db_name) > 30 else db_name or "",
                            className="text-muted d-block",
                            style={"fontSize": "0.7rem", "lineHeight": "1.1"},
                            title=db_name if db_name else "",
                        ),
                        html.Small(
                            f"(taxid: {db_taxid})" if db_taxid else "",
                            className="text-muted d-block",
                            style={"fontSize": "0.65rem", "opacity": "0.8"},
                        ),
                    ]) if db_taxid or db_name else None,
                ]),
            ], width=2),

            # Public-taxonomy name check (optional, network-dependent). A
            # muted dash rather than a red cross when absent: not looking a
            # name up is the normal state on an offline field machine, and a
            # cross reads as a failure. It must never look like a verdict on
            # detectability -- that is the "In Database" column to its left.
            dbc.Col([
                html.I(
                    className="bi bi-check-circle text-secondary" if validated else "bi bi-dash text-muted",
                    id={"type": "watchlist-row-validated", "index": row_key},
                    style={"cursor": "pointer"} if validated else {},
                    title=(
                        "Name looked up in public taxonomy (naming only)"
                        if validated else "Name not looked up"
                    ),
                ),
            ], width=1),

            # Genome status
            dbc.Col([
                html.Div([
                    # Genome download indicator
                    html.I(
                        className="bi bi-file-earmark-text-fill text-success" if has_genome else "bi bi-file-earmark text-muted",
                        title="Genome: Downloaded" if has_genome else "Genome: Not downloaded",
                        style={"fontSize": "1rem"},
                    ),
                    # BLAST DB indicator
                    html.I(
                        className="bi bi-database-fill text-info ms-1" if has_blast_db else "bi bi-database text-muted ms-1",
                        title="BLAST DB: Ready" if has_blast_db else "BLAST DB: Not built",
                        style={"fontSize": "0.9rem"},
                    ) if has_genome else None,
                ]),
            ], width=1),

            # Actions
            dbc.Col([
                dbc.ButtonGroup([
                    dbc.Button(
                        [html.I(className="bi bi-pencil me-1"), "Edit"],
                        id={"type": "watchlist-row-edit", "index": row_key},
                        size="sm",
                        color="secondary",
                        outline=True,
                        title=f"Edit {name}",
                    ),
                    dbc.Button(
                        [html.I(className="bi bi-check2-circle me-1"), "Verify"],
                        id={"type": "watchlist-row-validate", "index": row_key},
                        size="sm",
                        color="info",
                        outline=True,
                        title=f"Validate {name} against NCBI/GTDB taxonomy",
                    ),
                    dbc.Button(
                        [
                            html.I(className="bi bi-toggle-on" if enabled else "bi bi-toggle-off"),
                        ],
                        id={"type": "watchlist-row-toggle", "index": row_key},
                        # The state a click asks for, never a flip of the
                        # held one (plan 4d, decision 3).
                        value="off" if enabled else "on",
                        size="sm",
                        color="success" if enabled else "secondary",
                        outline=not enabled,
                        title=f"{'Disable' if enabled else 'Enable'} {name}",
                    ),
                ] + ([
                    # A custom species can be removed (D6); an entry of a
                    # watchlist file only switched off.
                    dbc.Button(
                        html.I(className="bi bi-trash"),
                        id={"type": "watchlist-row-remove", "index": row_key},
                        size="sm",
                        color="danger",
                        outline=True,
                        title=f"Remove {name}",
                    ),
                ] if entry.get("custom") else []), size="sm"),
            ], width=3),
        ], align="center", className=row_class),
    ], className="pathogen-row")


def _create_nested_pathogen_row(entry: Dict[str, Any], watchlist_id: str) -> html.Div:
    """
    Create a single pathogen row for the nested watchlist view.

    Args:
        entry: Entry dict from WatchlistManager
        watchlist_id: ID of the parent watchlist

    Returns:
        html.Div containing the pathogen row
    """
    taxid = entry.get("taxid", 0)
    # Address the manager by its storage key (see create_pathogen_row); a
    # missing/None manager_key (watchlist not enabled) falls back to the
    # NCBI taxid, and the toggle callback's unresolvable-id guard applies.
    row_key = entry.get("manager_key") or taxid
    name = entry.get("name", "Unknown")
    threat_level = entry.get("threat_level", "moderate")
    threshold = entry.get("alert_threshold")
    if threshold is None:
        # Show the threshold the entry will screen at, not a flat placeholder.
        threshold = default_alert_threshold(threat_level)
    enabled = entry.get("enabled", True)


    row_class = "py-1 border-bottom"
    if not enabled:
        row_class += " opacity-50"

    return html.Div([
        dbc.Row([
            # Checkbox for individual selection
            dbc.Col([
                dbc.Checkbox(
                    id={"type": "watchlist-nested-pathogen-toggle", "index": row_key, "watchlist": watchlist_id},
                    value=enabled,
                ),
            ], width=1),

            # Name
            dbc.Col([
                html.Span(
                    name,
                    className="small" + (" text-decoration-line-through" if not enabled else ""),
                    title=f"TaxID: {taxid}"
                ),
            ], width=5),

            # Threat level badge
            dbc.Col([
                threat_badge(threat_level, className="small"),
            ], width=2),

            # Threshold. An entry is edited from the main table's Edit
            # button; the nested row has no control of its own (D11).
            dbc.Col([
                html.Small(str(threshold)),
            ], width=4),
        ], align="center", className=row_class),
    ], className="nested-pathogen-row")


def _create_watchlist_pathogen_list(pathogens: List[Dict[str, Any]], watchlist_id: str) -> html.Div:
    """
    Create the nested pathogen list for an expandable watchlist.

    Args:
        pathogens: List of pathogen entry dicts
        watchlist_id: ID of the parent watchlist

    Returns:
        html.Div containing the pathogen list with individual toggles
    """
    if not pathogens:
        return html.Div(
            "No pathogens in this watchlist.",
            className="text-muted fst-italic py-2"
        )

    # Header row
    header = dbc.Row([
        dbc.Col(html.Small("", className="fw-bold"), width=1),
        dbc.Col(html.Small("Name", className="fw-bold"), width=5),
        dbc.Col(html.Small("Threat", className="fw-bold"), width=2),
        dbc.Col(html.Small("Threshold", className="fw-bold"), width=4),
    ], className="py-1 border-bottom bg-white sticky-top")

    # Pathogen rows
    rows = [header]
    for entry in pathogens:
        rows.append(_create_nested_pathogen_row(entry, watchlist_id))

    return html.Div(rows, style={"maxHeight": "250px", "overflowY": "auto"})


def create_watchlist_file_item(wl: Dict[str, Any]) -> html.Div:
    """
    Create an expandable watchlist file item for the files section.

    The pathogen rows are NOT embedded here: dbc.Collapse mounts its
    children regardless of ``is_open``, and pre-rendering every watchlist's
    rows put ~4,400 components (311 nested rows) into the DOM before the
    operator expanded anything. The collapse holds an empty placeholder
    that ``toggle_watchlist_expand`` fills on open and clears on close.

    Args:
        wl: Watchlist metadata dict

    Returns:
        html.Div containing the expandable watchlist item
    """
    wl_id = wl.get("id", "")
    name = wl.get("name", "Unknown")
    description = wl.get("description", "")
    pathogen_count = wl.get("pathogen_count", 0)
    enabled = wl.get("enabled", False)
    source = wl.get("source", "builtin")
    file_path = wl.get("file_path", "")

    source_colors = {
        "builtin": "primary",
        "user": "success",
        "project": "warning",
    }

    return html.Div([
        # Main row with expand trigger
        dbc.Row([
            # Checkbox (separate from expand trigger)
            dbc.Col([
                dbc.Checkbox(
                    id={"type": "watchlist-file-toggle", "index": wl_id},
                    value=enabled,
                    className="d-inline-block",
                ),
            ], width=1, className="pe-0"),

            # Clickable expand area
            dbc.Col([
                html.Div([
                    html.I(
                        className="bi bi-chevron-right me-2",
                        id={"type": "watchlist-expand-icon", "index": wl_id},
                        style={"transition": "transform 0.2s", "fontSize": "16px"}
                    ),
                    html.Span(name, className="fw-bold"),
                    dbc.Badge(
                        source.title(),
                        color=source_colors.get(source, "secondary"),
                        pill=True,
                        className="ms-2 small",
                    ),
                    # Enabled/disabled status badge
                    dbc.Badge(
                        "Active" if enabled else "Off",
                        color="success" if enabled else "secondary",
                        pill=True,
                        className="ms-2 small",
                    ),
                ], style={"cursor": "pointer"},
                   className="watchlist-expand-trigger",
                   id={"type": "watchlist-expand-trigger", "index": wl_id},
                   n_clicks=0),
            ], width=5),

            # Pathogen count, and the file this actually came from. The path
            # is the only thing that distinguishes two copies of the same
            # watchlist in different tiers -- an operator editing the wrong
            # copy otherwise sees no change and no explanation.
            dbc.Col([
                html.Small(
                    f"{pathogen_count} pathogens",
                    className="text-muted d-block",
                ),
                html.Small(
                    file_path,
                    className="text-muted font-monospace d-block text-truncate",
                    style={"fontSize": "0.7rem"},
                    title=file_path,
                ) if file_path else "",
            ], width=3),

            # Actions
            dbc.Col([
                dbc.Button(
                    html.I(className="bi bi-trash"),
                    id={"type": "watchlist-file-delete", "index": wl_id},
                    size="sm",
                    color="danger",
                    outline=True,
                    title="Remove custom watchlist",
                    style={"display": "inline-block" if source == "user" else "none"},
                ),
            ], width=3, className="text-end"),
        ], align="center", className="py-2 border-bottom"),

        # Description (if any)
        html.Small(description, className="text-muted d-block ms-4 mb-1") if description else None,

        # Collapsible pathogen list; content is rendered on expand and
        # cleared on collapse by toggle_watchlist_expand.
        dbc.Collapse(
            html.Div(
                id={"type": "watchlist-pathogen-collapse-content",
                    "index": wl_id},
                className="ps-4 py-2 bg-light border-start border-3 border-primary ms-3 rounded-bottom",
            ),
            id={"type": "watchlist-pathogen-collapse", "index": wl_id},
            is_open=False,
        ),

    ], className=f"watchlist-file-item {'watchlist-enabled' if enabled else 'watchlist-disabled'}")


def create_api_lookup_result(
    ncbi_result: Optional[Dict[str, Any]] = None,
    gtdb_result: Optional[Dict[str, Any]] = None,
) -> html.Div:
    """
    Create the API lookup results display.

    Args:
        ncbi_result: NCBI lookup result dict
        gtdb_result: GTDB lookup result dict

    Returns:
        html.Div containing the results
    """
    items = []

    if ncbi_result:
        items.append(
            dbc.Card([
                dbc.CardBody([
                    dbc.Row([
                        dbc.Col([
                            dbc.Badge("NCBI", color="primary", className="me-2"),
                            html.Strong(ncbi_result.get("sciname", "")),
                            html.Small(f" (taxid: {ncbi_result.get('taxid', '')})", className="text-muted"),
                        ], width=8),
                        dbc.Col([
                            dbc.Button(
                                "Use This",
                                id="watchlist-use-ncbi-btn",
                                size="sm",
                                color="primary",
                                outline=True,
                            ),
                        ], width=4, className="text-end"),
                    ]),
                    html.Small([
                        html.Strong("Common name: "),
                        ncbi_result.get("commonname", "N/A"),
                    ], className="text-muted d-block"),
                    html.Small([
                        html.Strong("Rank: "),
                        ncbi_result.get("rank", "N/A"),
                    ], className="text-muted d-block"),
                ]),
            ], className="mb-2"),
        )

    if gtdb_result:
        items.append(
            dbc.Card([
                dbc.CardBody([
                    dbc.Row([
                        dbc.Col([
                            dbc.Badge("GTDB", color="success", className="me-2"),
                            html.Strong(gtdb_result.get("species", "")),
                        ], width=8),
                        dbc.Col([
                            dbc.Button(
                                "Use This",
                                id="watchlist-use-gtdb-btn",
                                size="sm",
                                color="success",
                                outline=True,
                            ),
                        ], width=4, className="text-end"),
                    ]),
                    html.Small([
                        html.Strong("Taxonomy: "),
                        gtdb_result.get("gtdb_taxonomy", "N/A"),
                    ], className="text-muted d-block"),
                ]),
            ], className="mb-2"),
        )

    if not items:
        return html.Div(
            "No results found in NCBI or GTDB.",
            className="text-muted text-center py-3",
        )

    return html.Div(items)


def create_missing_genome_item(entry: Dict[str, Any]) -> html.Div:
    """
    Create a single item for the missing genomes list.

    Args:
        entry: Watchlist entry dict with taxid, name, threat_level, etc.

    Returns:
        html.Div containing the missing genome item
    """
    from nanometa_live.core.utils.genome_manager import genome_cache_taxid

    taxid = entry.get("taxid", 0)
    # The Download button names the genome as the counts do: the database
    # taxid first (F4), so the fetched genome lands where the row looks.
    genome_taxid = genome_cache_taxid(entry) or taxid
    name = entry.get("name", "Unknown")
    threat_level = entry.get("threat_level", "moderate")

    return html.Div([
        dbc.Row([
            dbc.Col([
                html.Span(name, className="fw-bold"),
                html.Small(f" (taxid: {taxid})", className="text-muted"),
            ], width=6),
            dbc.Col([
                threat_badge(threat_level, className="me-1"),
            ], width=2),
            dbc.Col([
                html.I(
                    className="bi bi-exclamation-triangle text-warning me-1",
                    title="Genome not downloaded",
                ),
                html.Small("Not downloaded", className="text-muted"),
            ], width=3),
            dbc.Col([
                dbc.Button(
                    html.I(className="bi bi-download"),
                    id={"type": "genome-download-single-btn", "index": genome_taxid},
                    color="primary",
                    size="sm",
                    outline=True,
                    className="p-1",
                    title="Download genome",
                    n_clicks=0,
                ),
            ], width=1, className="text-end"),
        ], align="center", className="py-1 border-bottom"),
    ], className="missing-genome-item")


def create_genome_item(genome_meta: Dict[str, Any]) -> html.Div:
    """
    Create a single genome item for the downloaded genomes list.

    Args:
        genome_meta: GenomeMetadata dict with taxid, species_name, accession, etc.

    Returns:
        html.Div containing the genome item
    """
    taxid = genome_meta.get("taxid", 0)
    species = genome_meta.get("species_name", "Unknown")

    # Fall back to watchlist name if stored name is unresolved
    if species.startswith("Unknown") and taxid:
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        try:
            wm = get_watchlist_manager()
            entry = wm.get_entry_by_taxid(taxid)
            if entry and entry.name:
                species = entry.name
        except Exception:
            logger.debug("Watchlist name fallback failed for taxid %s", taxid, exc_info=True)
    accession = genome_meta.get("accession", "")
    source = genome_meta.get("source", "ncbi")
    kingdom = genome_meta.get("kingdom", "Unknown")
    has_blast = genome_meta.get("blast_db_path") is not None
    # Also check filesystem if metadata lacks blast_db_path
    if not has_blast and taxid:
        try:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            has_blast = get_genome_manager().has_blast_db(taxid)
        except Exception:
            logger.debug("BLAST DB filesystem check failed for taxid %s", taxid, exc_info=True)
    file_size = genome_meta.get("file_size", 0)
    size_mb = round(file_size / (1024 * 1024), 2) if file_size else 0

    source_labels = {
        "gtdb": "GTDB", "ncbi": "NCBI", "ncbi_virus": "NCBI Virus",
        "ncbi_cli": "NCBI", "discovered": "Local",
    }
    source_label = source_labels.get(source, source.upper())
    source_color = "success" if source == "gtdb" else "primary"

    return html.Div([
        dbc.Row([
            dbc.Col([
                html.Span(species, className="fw-bold"),
                html.Small(f" (taxid: {taxid})", className="text-muted"),
            ], width=5),
            dbc.Col([
                dbc.Badge(source_label, color=source_color, className="me-1"),
                dbc.Badge(kingdom, color="secondary", className="me-1"),
                dbc.Badge(
                    "BLAST DB",
                    color="info" if has_blast else "light",
                    className="me-1",
                    style={"opacity": "1" if has_blast else "0.5"},
                ),
            ], width=3),
            dbc.Col([
                html.Small(accession, className="text-muted font-monospace"),
            ], width=2),
            dbc.Col([
                html.Small(f"{size_mb} MB", className="text-muted"),
                dbc.Button(
                    html.I(className="bi bi-trash"),
                    id={"type": "genome-delete-btn", "index": taxid},
                    color="danger",
                    size="sm",
                    outline=True,
                    className="ms-2 p-1",
                    title="Delete genome",
                    n_clicks=0,
                ),
            ], width=2, className="text-end"),
        ], align="center", className="py-1 border-bottom"),
    ], className="genome-item")


def create_api_details_content(entry: Dict[str, Any]) -> html.Div:
    """
    Create the API validation details content for the modal.

    Args:
        entry: Entry dict with validation data

    Returns:
        html.Div containing the details
    """
    name = entry.get("name", "Unknown")
    api_sciname = entry.get("api_sciname")
    api_commonname = entry.get("api_commonname")
    api_rank = entry.get("api_rank")
    lineage = entry.get("lineage", [])
    validation_date = entry.get("validation_date")
    ncbi_link = entry.get("ncbi_link")
    gtdb_link = entry.get("gtdb_link")
    gtdb_taxonomy = entry.get("gtdb_taxonomy")

    return html.Div([
        # Header
        html.H5(name, className="mb-3"),

        # API-verified name
        html.Div([
            html.Strong("API Verified Name: "),
            html.Span(api_sciname or "N/A"),
        ], className="mb-2") if api_sciname else None,

        # Common name
        html.Div([
            html.Strong("Common Name: "),
            html.Span(api_commonname or "N/A"),
        ], className="mb-2") if api_commonname else None,

        # Rank
        html.Div([
            html.Strong("Taxonomic Rank: "),
            html.Span(api_rank or "N/A"),
        ], className="mb-2") if api_rank else None,

        # Lineage
        html.Div([
            html.Strong("Lineage: "),
            html.Div([
                dbc.Badge(taxon, color="secondary", className="me-1 mb-1")
                for taxon in lineage
            ] if lineage else [html.Span("N/A", className="text-muted")]),
        ], className="mb-3"),

        # GTDB taxonomy
        html.Div([
            html.Strong("GTDB Taxonomy: "),
            html.Code(gtdb_taxonomy, className="small"),
        ], className="mb-3") if gtdb_taxonomy else None,

        # Links
        html.Div([
            html.Strong("External Links: "),
            html.Div([
                html.A(
                    [html.I(className="bi bi-box-arrow-up-right me-1"), "NCBI Taxonomy"],
                    href=ncbi_link,
                    target="_blank",
                    className="btn btn-outline-primary btn-sm me-2",
                ) if ncbi_link else None,
                html.A(
                    [html.I(className="bi bi-box-arrow-up-right me-1"), "GTDB"],
                    href=gtdb_link,
                    target="_blank",
                    className="btn btn-outline-success btn-sm",
                ) if gtdb_link else None,
            ]),
        ], className="mb-3"),

        # Validation date
        html.Div([
            html.Small([
                html.Strong("Validated: "),
                html.Span(validation_date or "Unknown"),
            ], className="text-muted"),
        ]),
    ])
