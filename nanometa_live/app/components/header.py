"""
Header component for Nanometa Live.

This module defines the header component that appears at the top of the application,
containing the title, status indicators, and control buttons.
"""

from dash import html
import dash_bootstrap_components as dbc
import dash_daq as daq


def create_header(title="Nanometa Live", *, new_interface_link: bool = False):
    """
    Create the header component for the Nanometa Live application.

    Args:
        title: Title to display in the header
        new_interface_link: Show a link to the /v2 preview interface

    Returns:
        A dash component representing the header
    """
    return html.Div([
        # Notification store is defined in main app.py to avoid duplication

        dbc.Row([
            # Title and logo
            dbc.Col([
                html.Div([
                    html.Img(
                        src="/assets/logo.png",
                        alt="Nanometa Live",
                        style={"height": "96px", "width": "auto"},
                        className="me-2",
                    ),
                    html.H2(
                        id="header-title",
                        className="mb-0 visually-hidden",
                        children=title,
                    ),
                    dbc.Badge(
                        "OFFLINE",
                        id="offline-mode-badge",
                        color="warning",
                        className="ms-2 align-self-center",
                        style={"display": "none", "fontSize": "0.7rem"}
                    ),
                    # A plain anchor: /v2 is a different page, served by the
                    # API server, so this is a full page load, not a Dash
                    # navigation.
                    *([html.A(
                        "New interface (preview)",
                        href="/v2/",
                        className="ms-3 small text-muted align-self-center",
                        id="new-interface-link",
                    )] if new_interface_link else []),
                ], className="d-flex align-items-center")
            # Content-sized outer columns: with fixed 4/5/3 widths the
            # controls overflowed a quarter of a 1366 px screen and spilled
            # over the status text. The status column takes what remains.
            ], width="auto"),

            # Status indicators
            dbc.Col([
                html.Div([
                    html.Div([
                        # Prominent status badge
                        html.Div([
                            daq.Indicator(
                                id="status-indicator",
                                label="",
                                color="gray",
                                value=True,
                                style={"marginRight": "8px"}
                            ),
                            html.Span(
                                id="status-text",
                                className="fw-bold",
                                children="STANDBY",
                                role="status",
                                style={"fontSize": "1.1rem", "letterSpacing": "0.5px"},
                                **{"aria-live": "polite"}
                            ),
                        ], className="d-flex align-items-center me-3"),
                        # Status detail text
                        html.Span(
                            id="status-details",
                            className="text-muted small",
                            children="Click 'Start Analysis' to begin"
                        ),
                        # Throughput tile (U1). Lives between status-details
                        # and the elapsed-time block per the 2026-05-09 UX
                        # spec; the inner content + className are owned by
                        # update_throughput_tile.
                        html.Div(
                            id="throughput-tile",
                            children=[],
                            className="throughput-tile ms-3 small text-muted",
                            role="status",
                            **{"aria-live": "polite"},
                        ),
                        # Elapsed time display (prominent when running)
                        html.Div([
                            html.I(className="bi bi-stopwatch me-1"),
                            html.Span(
                                id="elapsed-time-display",
                                children="00:00:00",
                                style={"fontSize": "1.1rem", "fontWeight": "600"}
                            ),
                        ], className="elapsed-time ms-3", id="elapsed-time-container", style={"display": "none"}),
                        # Countdown timer
                        html.Div([
                            html.I(className="bi bi-clock me-1"),
                            html.Span(id="update-countdown", children="Next: --s"),
                        ], className="update-timer ms-3", style={"fontSize": "0.85rem"}),
                        # Pipeline stage display
                        html.Div([
                            html.Span(id="current-pipeline-stage", children=""),
                            html.Span(id="pipeline-progress-text", children="", className="text-muted small ms-2")
                        ], className="pipeline-info ms-3", id="pipeline-stage-container", style={"display": "none"})
                    ], className="d-flex align-items-center flex-wrap", **{"aria-label": "Analysis status"})
                ], className="d-flex justify-content-center h-100")
            ], style={"minWidth": 0}),

            # Control buttons
            dbc.Col([
                html.Div([
                    # Offline/online toggle. Flips network access live (NCBI/
                    # GTDB/genome clients are re-initialised) and persists the
                    # choice. The OFFLINE badge above mirrors the same state.
                    html.Div(
                        [
                            dbc.Switch(
                                id="offline-mode-toggle",
                                label="Offline",
                                value=False,
                                className="mb-0",
                            ),
                            html.I(className="bi bi-info-circle text-muted ms-1",
                                   id="offline-toggle-info",
                                   style={"cursor": "help"}),
                            dbc.Tooltip(
                                "Offline mode makes no network calls (no NCBI/GTDB "
                                "taxonomy or genome downloads, no GitHub pipeline "
                                "probe). Use it on air-gapped or field machines. "
                                "The change takes effect immediately and is saved.",
                                target="offline-toggle-info",
                            ),
                        ],
                        className="d-flex align-items-center me-3 align-self-center",
                        title="Toggle offline (no network) mode",
                    ),

                    # Readiness indicator with hover details
                    html.Div(
                        id="readiness-indicator",
                        children=[
                            # What is true before the first check has
                            # answered: render_readiness_badge(None). It said
                            # "Ready" here, whatever the checks then found.
                            dbc.Badge(
                                [html.I(className="bi bi-hourglass-split me-1"), "Checking..."],
                                id="readiness-badge",
                                color="secondary",
                                className="me-2 align-self-center",
                                pill=True,
                                style={"cursor": "pointer", "fontSize": "0.85rem"},
                            ),
                            dbc.Popover(
                                id="readiness-popover",
                                target="readiness-badge",
                                trigger="hover",
                                placement="bottom",
                                children=[
                                    dbc.PopoverHeader("Readiness Checks"),
                                    dbc.PopoverBody(
                                        id="readiness-popover-body",
                                        children="Loading...",
                                    ),
                                ],
                            ),
                        ],
                        style={"display": "inline-block"}
                    ),

                    dbc.Badge(
                        "Session saved",
                        id="config-status-badge",
                        color="success",
                        className="me-2 align-self-center",
                        pill=True,
                        style={"fontSize": "0.75rem", "display": "none"}
                    ),

                    # A native title=, not a dbc.Tooltip: the tooltip's text
                    # changes at the moment the button flips Start <-> Stop,
                    # and a dbc.Tooltip renders into a portal on <body> that
                    # the tooltip library detaches on its own. Rewriting its
                    # children while it was open made React remove a node it
                    # no longer owned, which threw NotFoundError
                    # ("removeChild") twice per flip in the browser console
                    # (round-4 audit, H35; reproduced 2026-09-02 with a
                    # removeChild hook naming this node). Organism cards use
                    # native title= for the same class of reason.
                    dbc.Button(
                        [html.I(className="bi bi-play-fill me-2"), "Start Analysis"],
                        id="start-stop-button",
                        color="primary",
                        size="lg",
                        className="me-2",
                        # Until update_control_button has read the checks.
                        disabled=True,
                        title="Begin analysing DNA samples for organisms of interest",
                    ),
                ], className="d-flex justify-content-end align-items-center")
            ], width="auto")
        ], className="py-3 border-bottom align-items-center"),

        # Stop Analysis Confirmation Modal
        dbc.Modal([
            dbc.ModalHeader(
                dbc.ModalTitle([
                    html.I(className="bi bi-exclamation-triangle-fill text-warning me-2"),
                    "Stop Analysis?"
                ]),
                close_button=True
            ),
            dbc.ModalBody(
                "Are you sure you want to stop the analysis? "
                "This will terminate the running pipeline."
            ),
            dbc.ModalFooter([
                dbc.Button(
                    "Cancel",
                    id="cancel-stop-analysis",
                    color="secondary",
                    className="me-2"
                ),
                dbc.Button(
                    [html.I(className="bi bi-stop-fill me-2"), "Stop Analysis"],
                    id="confirm-stop-analysis",
                    color="danger"
                ),
            ])
        ], id="stop-confirm-modal", is_open=False, centered=True),

        # Notifications are rendered by the unified toast-container in the
        # main layout (see display_toast); there is no longer a separate
        # header notification area.
    ], className="header mb-4", role="banner")