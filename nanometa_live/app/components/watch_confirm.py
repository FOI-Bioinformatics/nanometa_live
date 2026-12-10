"""The dialog that Dash asks with before a star switches off an organism with
a present alert; its callbacks are in ``app/tabs/watch_confirm.py``."""

from typing import Any, List

import dash_bootstrap_components as dbc
from dash import dcc, html


def watch_confirm_dialog() -> List[Any]:
    """The question's Store and its dialog, for the Organisms layout."""
    return [
        dcc.Store(id="watch-confirm-question"),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle(id="watch-confirm-title"),
                            close_button=False),
            dbc.ModalBody(html.P(id="watch-confirm-text", className="mb-0")),
            dbc.ModalFooter([
                dbc.Button("Keep watching", id="watch-confirm-keep",
                           color="primary", className="me-2"),
                dbc.Button("Switch off", id="watch-confirm-off",
                           color="secondary", outline=True),
            ]),
        ], id="watch-confirm-modal", is_open=False, centered=True),
    ]
