"""
Classification visualization layout for Nanometa Live v2.0.

This layout combines Sankey and Sunburst visualizations into a single
tab with toggleable views, supporting per-sample and aggregated analysis.

MODERNIZED: Added explanatory text, help sections, and operator-friendly guidance.
"""

from dash import html, dcc
import dash_bootstrap_components as dbc

from nanometa_live.app.utils.plotly_theme import CHART_CONFIG


def create_classification_layout() -> html.Div:
    """
    Create the classification tab layout with Sankey/Sunburst toggle.

    Returns:
        html.Div containing the classification visualization components
    """
    return html.Div([dbc.Container([
        # Set by scale_min_reads_default whenever it programmatically raises the
        # minimum-sequences floor for an aggregated multi-barcode view. The plot
        # callback reads the filter input as State (manual edits wait for
        # Apply), so it needs this explicit signal to redraw at the new floor
        # instead of the value it captured before the rescale landed.
        dcc.Store(id='classification-autoscale-applied', data=None),
        # The results fingerprint the chart callback last drew in this tab.
        dcc.Store(id='classification-rendered-fp'),

        # Header row with title, view toggle, and color scheme
        dbc.Row([
            # Title + view selector
            dbc.Col([
                html.H4("Organism Classification", className="mb-2"),
                html.Small(
                    "Shows how detected organisms are related to each other in the tree of life",
                    className="text-muted d-block mb-2"
                ),
                dbc.RadioItems(
                    id='classification-view-type',
                    options=[
                        {'label': ' Flow View (Sankey)', 'value': 'sankey'},
                        {'label': ' Ring View (Sunburst)', 'value': 'sunburst'}
                    ],
                    value='sankey',
                    inline=True,
                    className="mb-0"
                ),
            ], md=8),

            # Color scheme selector
            dbc.Col([
                html.Label("Color by:", className="fw-bold mb-1", style={"fontSize": "0.9rem"}),
                dbc.Select(
                    id='classification-color-scheme',
                    # Lineage is the default: rank is already shown by the
                    # column (Sankey) or ring (Sunburst), so colouring by rank
                    # carried no information. The rank palettes remain.
                    options=[
                        {'label': 'By lineage (colour-blind safe)', 'value': 'lineage'},
                        {'label': 'By rank: Viridis', 'value': 'viridis'},
                        {'label': 'By rank: Tableau', 'value': 'tableau'},
                        {'label': 'By rank: Dark (high contrast)', 'value': 'dark'},
                    ],
                    value='lineage',
                ),
            ], md=3)
        ], className="mb-2", align="end"),

        # Essential filter - always visible (Phase 2.2)
        dbc.Row([
            dbc.Col([
                html.Label([
                    html.I(className="bi bi-funnel me-2"),
                    "Minimum DNA Sequences:"
                ], className="fw-bold"),
                dbc.InputGroup([
                    dbc.Input(
                        id='classification-filter-input',
                        type='number',
                        value=10,
                        min=1,
                        step=1
                    ),
                    dbc.Button(
                        "Apply",
                        id='apply-classification-settings',
                        color="primary"
                    )
                ]),
                html.Small(
                    "Hide organisms with fewer sequences than this value",
                    className="text-muted"
                )
            ], md=3),
            dbc.Col([
                html.Label([
                    html.I(className="bi bi-bar-chart-steps me-2"),
                    "Organisms Per Level:"
                ], className="fw-bold"),
                dbc.Select(
                    id='classification-max-taxa',
                    options=[
                        {'label': '5 organisms', 'value': '5'},
                        {'label': '10 organisms (default)', 'value': '10'},
                        {'label': '15 organisms', 'value': '15'},
                        {'label': '20 organisms', 'value': '20'},
                        {'label': '30 organisms', 'value': '30'},
                        {'label': '50 organisms', 'value': '50'},
                        {'label': 'All (no limit)', 'value': '0'},
                    ],
                    value='10',
                ),
                html.Small(
                    "Limit organisms shown at each classification level",
                    className="text-muted"
                )
            ], md=3),
            dbc.Col([
                html.Label([
                    html.I(className="bi bi-arrows-expand me-2"),
                    "Chart Height:"
                ], className="fw-bold"),
                dbc.Select(
                    id='classification-chart-height',
                    options=[
                        {'label': 'Auto (adaptive)', 'value': 'auto'},
                        {'label': 'Small (600px)', 'value': '600'},
                        {'label': 'Medium (800px)', 'value': '800'},
                        {'label': 'Large (1000px)', 'value': '1000'},
                        {'label': 'X-Large (1200px)', 'value': '1200'},
                        {'label': 'XX-Large (1500px)', 'value': '1500'},
                        {'label': 'Full Page (2000px)', 'value': '2000'},
                    ],
                    value='auto',
                ),
                html.Small(
                    "Auto adjusts based on number of taxa",
                    className="text-muted"
                )
            ], md=3),
            dbc.Col([
                dbc.Button(
                    [html.I(className="bi bi-download me-2"), "Export"],
                    id='export-classification-button',
                    color="secondary",
                    outline=True,
                    size="sm",
                    className="float-end"
                )
            ], md=3, className="d-flex align-items-end justify-content-end")
        ], className="mb-3"),

        # Advanced filter controls (collapsible - optional)
        dbc.Accordion([
            dbc.AccordionItem([
                dbc.Row([
                    # Domain selector
                    dbc.Col([
                        html.Label("Show Life Domains:", className="fw-bold"),
                        dcc.Dropdown(
                            id='classification-domains-input',
                            options=[
                                {'label': 'Bacteria (most common)', 'value': 'Bacteria'},
                                {'label': 'Archaea (rare microbes)', 'value': 'Archaea'},
                                {'label': 'Eukaryota (complex cells)', 'value': 'Eukaryota'},
                                {'label': 'Viruses', 'value': 'Viruses'}
                            ],
                            value=['Bacteria', 'Archaea', 'Eukaryota', 'Viruses'],
                            multi=True,
                            className="mb-2"
                        ),
                        html.Small(
                            "Select which major life groups to display",
                            className="text-muted"
                        )
                    ], md=5),

                    # Taxonomy levels selector
                    dbc.Col([
                        html.Label("Classification Levels to Show:", className="fw-bold"),
                        html.Div(
                            id='classification-levels-container',
                            children=[
                                # Preset selector with descriptive labels
                                html.Label("Preset Views:", className="fw-bold mt-2 mb-1", style={"fontSize": "0.9rem"}),
                                dbc.Select(
                                    id='classification-level-preset',
                                    options=[
                                        {'label': 'Standard (Phylum to Species)', 'value': 'standard'},
                                        {'label': 'Overview (Domain, Kingdom, Phylum, Class)', 'value': 'overview'},
                                        {'label': 'Species Focus (Family, Genus, Species)', 'value': 'species_focus'},
                                        {'label': 'Clinical (Family to Species)', 'value': 'clinical'},
                                        {'label': 'Full Taxonomy (all 8 levels)', 'value': 'full'},
                                        {'label': 'Subspecies Focus (Genus to Subspecies)', 'value': 'subspecies_focus'},
                                        {'label': 'Custom (select levels below)', 'value': 'custom'},
                                    ],
                                    value='standard',
                                ),
                                html.Small(
                                    "Standard: general analysis. Overview: broad community structure. "
                                    "Species Focus / Clinical: identification to species level.",
                                    className="text-muted d-block mt-1 mb-2"
                                ),
                                # Manual multi-select for custom level filtering
                                html.Label("Individual Levels:", className="fw-bold mt-2 mb-1", style={"fontSize": "0.9rem"}),
                                dcc.Dropdown(
                                    id='classification-levels-input',
                                    options=[
                                        {'label': 'Domain (broadest)', 'value': 'D'},
                                        {'label': 'Kingdom', 'value': 'K'},
                                        {'label': 'Phylum (major group)', 'value': 'P'},
                                        {'label': 'Class', 'value': 'C'},
                                        {'label': 'Order', 'value': 'O'},
                                        {'label': 'Family', 'value': 'F'},
                                        {'label': 'Genus (closely related)', 'value': 'G'},
                                        {'label': 'Species (most specific)', 'value': 'S'},
                                        # Subspecies / strain (Kraken2 S1). Not
                                        # in the default presets: the species
                                        # node's value already includes its
                                        # children, so adding this level splits
                                        # that flow rather than adding to it.
                                        # Offered because a database that
                                        # resolves F. tularensis Type A from
                                        # Type B carries a distinction worth
                                        # seeing.
                                        {'label': 'Subspecies / strain', 'value': 'S1'}
                                    ],
                                    value=['P', 'C', 'O', 'F', 'G', 'S'],  # Match 'standard' preset
                                    multi=True,
                                    className="mb-2"
                                ),
                                html.Small(
                                    "Select 'Custom' preset to freely choose levels. "
                                    "At least 2 levels are needed for Sankey diagrams.",
                                    className="text-muted"
                                )
                            ]
                        )
                    ], md=7)
                ])
            ], title="Advanced Settings (Domain filters, taxonomy levels)", id="classification-filters-accordion")
        ], start_collapsed=True, className="mb-3"),

        # Divider
        html.Hr(),

        # Visualization container
        dbc.Row([
            dbc.Col([
                dcc.Loading(
                    id='classification-loading',
                    type='default',
                    children=[
                        dcc.Graph(
                            id='classification-plot',
                            config={
                                **CHART_CONFIG,
                                'toImageButtonOptions': {
                                    'format': 'svg',
                                    'filename': 'taxonomy_visualization',
                                    'height': 800,
                                    'width': 1200,
                                    'scale': 2,
                                }
                            },
                            # Height is controlled dynamically via figure.update_layout
                            style={
                                'width': '100%'
                            }
                        )
                    ]
                )
            ])
        ]),

        # Info message area
        dbc.Row([
            dbc.Col([
                html.Div(id='classification-info-message', className="mt-3")
            ])
        ]),

        # Hidden div for clientside label-repositioning callback
        html.Div(id='classification-label-reposition', style={'display': 'none'}),

        html.Hr(className="my-4"),

        # Help Section - contextual to selected chart type
        html.Div(id='classification-help-section'),

        # Export modal
        dbc.Modal([
            dbc.ModalHeader("Export Classification Visualization"),
            dbc.ModalBody([
                dbc.Row([
                    dbc.Col([
                        html.Label("Export Directory:"),
                        dbc.Input(
                            id='classification-export-dir',
                            type='text',
                            placeholder='Leave empty to use default (reports/)',
                        )
                    ])
                ], className="mb-3"),
                dbc.Row([
                    dbc.Col([
                        html.Label("Filename:"),
                        dbc.Input(
                            id='classification-export-filename',
                            type='text',
                            placeholder='classification_plot',
                        )
                    ])
                ])
            ]),
            dbc.ModalFooter([
                dbc.Button("Cancel", id='cancel-classification-export', color="secondary"),
                dbc.Button("Export", id='confirm-classification-export', color="primary")
            ])
        ], id='classification-export-modal', is_open=False),

    ], fluid=True)], className="p-4")
