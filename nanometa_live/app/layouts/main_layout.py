"""
Main results tab layout for Nanometa Live v2.0.

This module defines the layout for the main results tab, which displays the
species of interest and top matches from the analysis with multi-sample support.

MODERNIZED: Uses visual organism cards, watched species section, alert banners,
and operator-friendly design with progressive disclosure.

The layout is assembled from per-section builder functions (``_main_*``) so each
zone can be read and edited in isolation; ``create_main_layout`` composes them in
visual order. The builders return components only -- no callbacks or data access
-- and every component id is preserved exactly as the callbacks expect.
"""

from dash import html, dcc
import dash_bootstrap_components as dbc
import dash_ag_grid as dag

from nanometa_live.app.components.organism_components import (
    OrganismCard,
    OrganismSummaryCard,
)
from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.components.watch_confirm import watch_confirm_dialog
from nanometa_live.core.taxonomy.ranks import RANK_WORD_CODES, rank_plain_label
from nanometa_live.core.utils.validation_levels import validation_legend


#: The rank column's value formatter (JavaScript), generated from
#: ``rank_plain_label`` so the table and the cards use the same words.
RANK_COLUMN_FORMATTER = (
    "function(params) {  var m = {"
    + ",".join(f'"{code}": "{rank_plain_label(code)}"' for code in RANK_WORD_CODES)
    + "};  return m[params.value] || params.value;}"
)


def _main_export_actions():
    """Organism-results header with the compact export dropdown."""
    return dbc.Row([
        dbc.Col([
            html.Div([
                html.H4("Organism Results", className="mb-0 d-inline"),
                dbc.Badge(id="organism-results-count", children="0", color="primary", className="ms-2")
            ], className="d-flex align-items-center")
        ], md=8),
        dbc.Col([
            dbc.DropdownMenu(
                [
                    dbc.DropdownMenuItem([
                        html.I(className="bi bi-file-earmark-text me-2"),
                        "Export Report (TXT)"
                    ], id="export-all-txt"),
                    dbc.DropdownMenuItem([
                        html.I(className="bi bi-file-earmark-spreadsheet me-2"),
                        "Export Data (CSV)"
                    ], id="export-all-csv"),
                    dbc.DropdownMenuItem(divider=True),
                    dbc.DropdownMenuItem([
                        html.I(className="bi bi-file-earmark-excel me-2"),
                        "Export Excel (XLSX)"
                    ], id="export-all-xlsx"),
                ],
                label="Export",
                color="secondary",
                size="sm",
                className="float-end"
            )
        ], md=4, className="text-end")
    ], className="mb-3 align-items-center")


def _main_watched_species_section():
    """Watched-organisms card with BLAST tooltip and empty state."""
    return html.Div(id="watched-organisms-section", children=[
        dbc.Card([
            dbc.CardHeader([
                html.Div([
                    html.I(className="bi bi-star-fill text-warning me-2"),
                    html.H5("Watched Organisms", className="mb-0 d-inline"),
                    dbc.Badge(
                        "0",
                        id="watched-organisms-count",
                        color="secondary",
                        className="ms-2"
                    ),
                    # BLAST info tooltip (condensed)
                    html.Span([
                        html.I(
                            className="bi bi-info-circle text-muted ms-3",
                            id="blast-info-icon",
                            style={"cursor": "pointer"},
                            **{"aria-label": "BLAST validation information", "role": "img"}
                        ),
                        dbc.Tooltip(
                            "When BLAST validation is enabled, watched species are verified "
                            "against reference genomes. " + validation_legend(),
                            target="blast-info-icon",
                            placement="right"
                        )
                    ])
                ], className="d-flex align-items-center")
            ], className="bg-light"),
            dbc.CardBody([
                dcc.Loading(
                    id="loading-watched-organisms",
                    type="circle",
                    color="#ffc107",
                    children=[
                        html.Div(
                            id="watched-organisms-cards",
                            children=[
                                EmptyStateMessage(
                                    title="No Watched Organisms",
                                    message="Add species to your watchlist in the Watchlist & Preparation tab to monitor specific organisms.",
                                    icon="bi-star"
                                )
                            ]
                        )
                    ]
                )
            ])
        ], className="mb-4")
    ])


def _main_all_organisms_section():
    """All-organisms cards view (charts live in the Taxonomy tab)."""
    return html.Div([
        html.Div([
            html.H4("Top Organisms Found", className="mb-0 d-inline"),
            dbc.Badge(
                id="total-organisms-count",
                children="0",
                color="primary",
                className="ms-2"
            ),
            html.Small(
                "See Taxonomy tab for charts",
                className="ms-3 text-muted"
            ),
        ], className="d-flex align-items-center mb-3"),

        # Organism Cards
        dcc.Loading(
            id="loading-organism-cards",
            type="circle",
            color="#6f42c1",
            children=[
                html.Div(
                    id="organism-cards-container",
                    children=[
                        EmptyStateMessage(
                            title="Awaiting Results",
                            message="Organism cards will appear here once analysis is complete",
                            icon="bi-hourglass"
                        )
                    ],
                )
            ]
        )
    ], className="mb-4")


def _main_advanced_filters():
    """Collapsible advanced-filter controls accordion.

    The ranks offered, the defaults and the limits are the Organisms view
    model's, so these controls and the API's filters block cannot differ.
    """
    # Imported here: viewmodels.organisms imports the app package, whose
    # import reaches this module through app.layouts.
    from nanometa_live.viewmodels.organisms import (
        DEFAULT_MIN_ABUNDANCE, DEFAULT_RANKS, DEFAULT_TOP,
        ORGANISM_RANKS_OFFERED, TOP_MAX, TOP_MIN,
    )
    return dbc.Accordion([
        dbc.AccordionItem([
            dbc.Row([
                dbc.Col([
                    dbc.Label("Show Top:", html_for="top-organisms-count"),
                    dbc.Input(
                        id="top-organisms-count",
                        type="number",
                        min=TOP_MIN,
                        max=TOP_MAX,
                        value=DEFAULT_TOP,
                        placeholder="Number of organisms"
                    ),
                    dbc.FormText("Display top N organisms by abundance")
                ], md=3),
                dbc.Col([
                    dbc.Label("Minimum Abundance (%):", html_for="min-abundance"),
                    dbc.Input(
                        id="min-abundance",
                        type="number",
                        min=0,
                        max=100,
                        # "any": step=0.1 made 0.05 invalid in the browser,
                        # which then sent None and the filter stayed at 0.1.
                        step="any",
                        value=DEFAULT_MIN_ABUNDANCE,
                        placeholder="Minimum %"
                    ),
                    dbc.FormText("Hide organisms below this abundance (%); 0 shows all")
                ], md=3),
                dbc.Col([
                    dbc.Label("Taxonomic Rank:", html_for="tax-rank-filter"),
                    dbc.Checklist(
                        id="tax-rank-filter",
                        # Subspecies is offered separately, not folded into
                        # Species: a database that resolves them carries a
                        # distinction worth seeing (F. tularensis Type A vs
                        # Type B). It is off by default because the species
                        # row's cumul_reads already includes its children,
                        # so showing both at once lists the same reads twice
                        # to a reader.
                        options=[{"label": rank_plain_label(code), "value": code}
                                 for code in ORGANISM_RANKS_OFFERED],
                        value=list(DEFAULT_RANKS),
                        inline=True
                    )
                ], md=4),
                dbc.Col([
                    dbc.Button(
                        "Apply Filters",
                        id="apply-organism-filters",
                        color="primary",
                        className="mt-4"
                    )
                ], md=2, className="d-flex align-items-end")
            ])
        ], title="Advanced Filters (Optional)")
    ], start_collapsed=True, className="mb-4")


def _main_detailed_table():
    """Collapsible detailed organism data table for power users."""
    return dbc.Accordion([
        dbc.AccordionItem([
            html.Div([
                html.P(
                    "This table shows all technical details from the analysis. "
                    "Most operators can use the visual cards above for easier interpretation.",
                    className="text-muted mb-3"
                ),
                dag.AgGrid(
                    id="detailed-organism-table",
                    columnDefs=[
                        {"headerName": "Organism Name", "field": "name"},
                        {
                            "headerName": "Classification Level",
                            "field": "rank",
                            "valueFormatter": {
                                "function": RANK_COLUMN_FORMATTER
                            },
                        },
                        {
                            "headerName": "DNA Sequences",
                            "field": "reads",
                            "type": "numericColumn",
                            "valueFormatter": {"function": "d3.format(',')(params.value)"},
                        },
                        {
                            "headerName": "Abundance (%)",
                            "field": "abundance",
                            "cellStyle": {"fontWeight": "bold"},
                        },
                        {
                            "headerName": "Database ID",
                            "field": "taxid",
                            "hide": True,
                        },
                    ],
                    rowData=[],
                    defaultColDef={"sortable": True, "filter": True, "resizable": True},
                    # ``getRowId`` keys each row by its taxid so AgGrid
                    # can match rows across rowData updates on the 30s
                    # interval tick. Without it, every tick rebuilds
                    # all DOM rows from scratch and clobbers the
                    # operator's sort, filter, and row selection. With
                    # it, AgGrid updates only the cells whose values
                    # changed and preserves interaction state.
                    dashGridOptions={
                        "pagination": True,
                        "paginationPageSize": 25,
                        # The selector must include the configured page size
                        # (AG Grid error #94/#95 console warnings otherwise).
                        "paginationPageSizeSelector": [10, 25, 50, 100],
                        # getRowId must return a string (error #25); taxid is
                        # an integer in rowData. Plain concatenation, because
                        # dash-ag-grid's expression parser does not resolve
                        # the String() global (it yields undefined row ids).
                        "getRowId": {"function": "params.data.taxid + ''"},
                        # Inert selection: dash-ag-grid re-applies its
                        # selectedRows prop after every rowData update, and
                        # AG Grid 33 warns (#132) when the selection module
                        # is disabled. Checkboxes and click selection off
                        # keep the table read-only while making that
                        # internal call legal. Same on every updated grid.
                        "rowSelection": {
                            "mode": "singleRow",
                            "checkboxes": False,
                            "enableClickSelection": False,
                        },
                    },
                )
            ])
        ], title="Detailed Data Table (Advanced)")
    ], start_collapsed=True, className="mb-4")


def _main_help_card():
    """Static 'Need Help?' results-interpretation card."""
    return dbc.Card([
        dbc.CardHeader(html.H5("Need Help?", className="mb-0")),
        dbc.CardBody([
            html.P("Understanding Your Results:", className="fw-bold mb-2"),
            html.Ul([
                html.Li([
                    html.Strong("Watched Organisms: "),
                    "Species you've added to your watchlist appear in the highlighted section"
                ]),
                html.Li([
                    html.Strong("Abundance bar: "),
                    "Shows what % of total DNA sequences belong to this organism"
                ]),
                html.Li([
                    html.Strong("DNA Sequences: "),
                    "Higher numbers indicate more confident identification"
                ]),
                html.Li([
                    html.Strong("Read support: "),
                    "High at 100 or more classified reads, moderate at 20 to 99, "
                    "low below that. It counts reads only and does not confirm "
                    "the identification; the Validation tab does"
                ]),
                html.Li([
                    html.Strong("BLAST Validation: "),
                    "When enabled, verifies watched species against reference genomes. ",
                    validation_legend(all_capitalised=False)
                ])
            ], className="mb-3"),
            dbc.Button(
                "View Full Operator Guide",
                id="view-operator-guide",
                color="info",
                outline=True
            )
        ])
    ], className="mb-4", style={"backgroundColor": "#f8f9fa"})


def _main_export_modal():
    """Organism-data export format/filename modal."""
    return dbc.Modal([
        dbc.ModalHeader("Export Organism Data"),
        dbc.ModalBody([
            dbc.Label("Select Format:"),
            dbc.RadioItems(
                id="export-format-select",
                options=[
                    {"label": "Text Report (.txt) - Human-readable summary", "value": "txt"},
                    {"label": "CSV Spreadsheet - For data analysis", "value": "csv"},
                    {"label": "Excel Workbook - Complete data", "value": "xlsx"}
                ],
                value="txt"
            ),
            html.Hr(),
            dbc.Label("Filename:", html_for="export-filename"),
            dbc.Input(
                id="export-filename",
                placeholder="organism_results",
                type="text"
            )
        ]),
        dbc.ModalFooter([
            dbc.Button("Export", id="confirm-export", color="primary"),
            dbc.Button("Cancel", id="cancel-export", color="secondary")
        ])
    ], id="export-modal", is_open=False)


def _main_operator_guide_modal():
    """Operator quick-reference guide modal."""
    return dbc.Modal([
        dbc.ModalHeader(
            dbc.ModalTitle([
                html.I(className="bi bi-book me-2"),
                "Operator Quick Reference Guide"
            ]),
            close_button=True
        ),
        dbc.ModalBody([
            # Status Indicators Section
            html.H5("Status Indicators", className="text-primary mb-3"),
            dbc.Row([
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-circle-fill text-success me-2"),
                        html.Strong("Green: "),
                        "System running normally, data current"
                    ], className="mb-2"),
                    html.Div([
                        html.I(className="bi bi-circle-fill text-warning me-2"),
                        html.Strong("Yellow: "),
                        "Attention needed, check alerts"
                    ], className="mb-2"),
                    html.Div([
                        html.I(className="bi bi-circle-fill text-danger me-2"),
                        html.Strong("Red: "),
                        "Critical - immediate action required"
                    ], className="mb-2"),
                ], md=6),
                dbc.Col([
                    html.Div([
                        html.I(className="bi bi-circle-fill text-secondary me-2"),
                        html.Strong("Gray: "),
                        "Pipeline paused or no data"
                    ], className="mb-2"),
                    html.Div([
                        html.I(className="bi bi-circle-fill text-info me-2"),
                        html.Strong("Blue: "),
                        "Information or processing"
                    ], className="mb-2"),
                ], md=6),
            ], className="mb-4"),

            html.Hr(),

            # Workflow Section
            html.H5("Basic Workflow", className="text-primary mb-3"),
            dbc.ListGroup([
                dbc.ListGroupItem([
                    html.Strong("1. Configure: "),
                    "Set input directory and Kraken2 database in Configuration tab"
                ]),
                dbc.ListGroupItem([
                    html.Strong("2. Prepare: "),
                    "Select organisms to monitor and download reference genomes "
                    "in the Watchlist & Preparation tab"
                ]),
                dbc.ListGroupItem([
                    html.Strong("3. Start: "),
                    "Click 'Start Analysis' to begin processing"
                ]),
                dbc.ListGroupItem([
                    html.Strong("4. Monitor: "),
                    "Watch Dashboard for pathogen alerts and status"
                ]),
                dbc.ListGroupItem([
                    html.Strong("5. Review: "),
                    "Check Organisms tab for detailed results"
                ]),
                dbc.ListGroupItem([
                    html.Strong("6. Export: "),
                    "Download reports using Export menu"
                ]),
            ], flush=True, className="mb-4"),

            html.Hr(),

            # Keyboard Shortcuts
            html.H5("Keyboard Shortcuts", className="text-primary mb-3"),
            dbc.Row([
                dbc.Col([
                    html.Kbd("Esc", className="me-2"),
                    "Dismiss notifications"
                ], className="mb-2"),
            ]),

            html.Hr(),

            # Tips
            html.H5("Tips", className="text-primary mb-3"),
            html.Ul([
                html.Li("Use the sample selector dropdown to filter by barcode"),
                html.Li("Click column headers in tables to sort data"),
                html.Li("Hover over elements for additional information"),
                html.Li("Enable BLAST validation for high-confidence pathogen detection"),
            ], className="mb-0"),
        ], className="p-3"),
        dbc.ModalFooter([
            dbc.Button(
                "Close",
                id="close-operator-guide",
                color="secondary",
                outline=True
            )
        ])
    ], id="operator-guide-modal", is_open=False, size="lg", scrollable=True)


def _on_demand_method_select():
    """The method of an on-demand validation."""
    # Imported here: the view models import the application package.
    from nanometa_live.viewmodels.on_demand import METHODS
    return dbc.Row([
        dbc.Col([
            dbc.Label("Validation Method:", html_for="on-demand-method-select"),
            dbc.Select(
                id="on-demand-method-select",
                options=[{"label": m.label, "value": m.value}
                         for m in METHODS],
                value=METHODS[0].value,
            ),
            dbc.FormText([html.Div(f"{m.label}: {m.detail}")
                          for m in METHODS]),
        ])
    ], className="mt-3 mb-2")


def _on_demand_running_controls():
    """What is shown while a validation runs: that closing leaves it running,
    and Cancel. No share of the work done is known, so none is shown."""
    return html.Div([
        html.P(id="on-demand-validation-running", className="mb-2"),
        html.Div([
            dbc.Spinner(size="sm", spinner_class_name="me-2"),
            html.Span("Closing this dialog leaves the validation running.",
                      className="text-muted me-3"),
            dbc.Button("Cancel validation", id="cancel-on-demand-validation",
                       color="danger", outline=True, size="sm"),
        ], className="d-flex align-items-center"),
        html.Div(id="validation-cancel-status", className="mt-2",
                 role="status", **{"aria-live": "polite"}),
    ], id="on-demand-validation-controls", style={"display": "none"})


def _main_on_demand_validation_modal():
    """The on-demand BLAST/minimap2 validation dialog. Its callbacks and the
    words it shows are in ``app/tabs/on_demand_dialog.py``."""
    return dbc.Modal([
        dbc.ModalHeader([
            html.I(className="bi bi-check2-square me-2 text-info"),
            dbc.ModalTitle("On-Demand BLAST Validation")
        ]),
        dbc.ModalBody([
            html.Div(id="validation-target-info"),
            _on_demand_method_select(),
            html.Hr(),
            html.Div(id="validation-status-text", className="mb-2",
                     role="status", **{"aria-live": "polite"}),
            _on_demand_running_controls(),
            html.Div(id="validation-results-section", children=[],
                     style={"display": "none"}),
        ]),
        dbc.ModalFooter([
            dbc.Button("Start Validation", id="start-on-demand-validation",
                       color="primary", className="me-2"),
            dbc.Button("Close", id="close-on-demand-validation",
                       color="secondary"),
        ])
    ], id="on-demand-validation-modal", is_open=False, size="lg", backdrop="static")


def _main_tab_stores():
    """The Organisms tab's dcc.Store components.

    Extracted so create_main_layout stays a readable list of sections (and
    under the code-size gate); these carry enough rationale to be worth their
    own block.
    """
    return [
        # Hidden store for species watchlist (synced with config)
        dcc.Store(id="main-watchlist-store", data=[], storage_type="session"),
        # Results fingerprint update_main_results last rendered. The callback is
        # background=True, and DiskcacheManager spawns a fresh worker process
        # per invocation, so its interval-backstop memo cannot live in a module
        # global -- it reset on every call and the guard never fired, making the
        # backstop tick re-parse the whole Kraken2 tree every poll. Not
        # session-persisted: a reload should re-render rather than trust a memo
        # for output it is no longer showing.
        dcc.Store(id="main-results-rendered-fp", data=None),

        # On-demand validation (app/tabs/on_demand_dialog.py).
        # {taxid, name, entry_id, sample} of the card Validate was pressed on.
        dcc.Store(id="on-demand-validation-target", data=None),
        # Written by the main-process gate for a page on this machine; the
        # validation worker starts from it and takes everything it needs. Without
        # ``data``: a Store given None writes it when it mounts, which started
        # a worker on every page load.
        dcc.Store(id="on-demand-validation-request"),
        # True while this page receives the progress of the running one.
        dcc.Store(id="on-demand-validation-mine", data=False),
        # {id, sentence, level} of the one that finished.
        dcc.Store(id="on-demand-validation-finished", data=None),
        # {organism, holder, orphaned, token} of the running one the dialog
        # names: what Cancel acts on and what the follow compares.
        dcc.Store(id="on-demand-validation-shown", data=None),
        # The id of the request this page stopped receiving (an outcome that
        # came, or a page that lost it).
        dcc.Store(id="on-demand-validation-left", data=None),
        # Runs while the dialog names a running validation.
        dcc.Interval(id="on-demand-validation-follow", interval=2000,
                     disabled=True),
    ]


def create_main_layout():
    """
    Create the layout for the main results tab.

    MODERNIZED: Visual organism cards, watched species section with alerts,
    plain language, operator-friendly design.
    Follows progressive disclosure: alert banner -> summary -> watched species
    -> other organisms -> detailed table (optional).

    Returns:
        A dash component representing the main results tab layout
    """
    return html.Div([
        *_main_tab_stores(),

        # Alert Banner for watched species (dynamic - populated by callback)
        html.Div(id="watched-species-alert-container", className="mb-3"),

        # Per-barcode freshness pills (U2). Populated by
        # update_organisms_freshness_row in app/tabs/main_tab.py.
        html.Div(
            id="organisms-freshness-row",
            className="d-flex flex-wrap gap-2 mb-3",
            role="status",
            **{"aria-live": "polite"},
        ),

        html.Hr(className="my-3"),

        # Summary Card (Top of page - most important info)
        html.Div(id="organism-summary-container", children=[
            EmptyStateMessage(
                title="No Organism Data",
                message="Select a sample or start an analysis to view organism results",
                icon="bi-bug"
            )
        ]),

        # Compact Export Actions (Dropdown menu - less visual clutter)
        _main_export_actions(),

        # Watched Species Section (Always visible with empty state)
        _main_watched_species_section(),

        # All Organisms Section (Cards view only - charts available in Taxonomy tab)
        _main_all_organisms_section(),

        # Advanced Filters (Collapsible - progressive disclosure)
        _main_advanced_filters(),

        # Detailed Data Table (Optional - for power users)
        _main_detailed_table(),

        # Help Section
        _main_help_card(),

        # Export modals
        _main_export_modal(),

        # Download component for file export
        dcc.Download(id="download-organism-data"),

        # Operator Guide Modal
        _main_operator_guide_modal(),

        # On-demand BLAST Validation Modal
        _main_on_demand_validation_modal(),
        *watch_confirm_dialog(),

    ], className="p-4")
