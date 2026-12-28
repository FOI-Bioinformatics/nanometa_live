"""Output-directory collision modal.

Rendered into the main app layout and triggered by
``start_or_prompt_stop`` when the user clicks Start with an output
directory that already contains nanometanf results. Three actions
are offered, with "Move existing to subfolder" as the default
(safest, no data loss).

Component contract:
    create_collision_modal()
        Returns a dbc.Modal with a fixed component tree. The body
        contents (which subdirs were found, the outdir path) are
        populated via callbacks at runtime by writing to the
        ``collision-modal-body`` Div's ``children`` prop.

Element ids the callbacks rely on:
    collision-modal             dbc.Modal (is_open prop is toggled)
    collision-modal-body        Div whose children describe the find
    collision-archive-btn       primary button: archive + start fresh
    collision-resume-btn        secondary button: continue with -resume
    collision-cancel-btn        light button: close, no run
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import html

# The dialog's sentences, sections and rows have one definition, the start
# plan's CollisionView, which the API sends as it is.
from nanometa_live.viewmodels import run_control as rc


def create_collision_modal() -> dbc.Modal:
    """Build the static modal scaffold; body contents are filled later."""
    return dbc.Modal(
        [
            dbc.ModalHeader(
                dbc.ModalTitle(
                    [
                        html.I(
                            className="bi bi-folder-fill text-warning me-2"
                        ),
                        "Results already exist in this folder",
                    ]
                ),
                close_button=True,
            ),
            dbc.ModalBody(id="collision-modal-body"),
            dbc.ModalFooter(
                [
                    dbc.Button(
                        "Cancel",
                        id="collision-cancel-btn",
                        color="light",
                        className="me-2",
                    ),
                    dbc.Button(
                        [
                            html.I(className="bi bi-play-fill me-2"),
                            "Continue (resume)",
                        ],
                        id="collision-resume-btn",
                        color="secondary",
                        className="me-2",
                    ),
                    dbc.Button(
                        [
                            html.I(className="bi bi-archive-fill me-2"),
                            "Move existing & start fresh",
                        ],
                        id="collision-archive-btn",
                        color="primary",
                    ),
                ]
            ),
        ],
        id="collision-modal",
        is_open=False,
        centered=True,
        size="lg",
        backdrop="static",
    )


def _with_code(text: str, token: str) -> list:
    """``text`` with its first ``token`` drawn as code, as Dash showed it."""
    before, found, after = text.partition(token)
    if not found:
        return [text]
    return [before, html.Code(token), after]


def _settings_items(rows) -> list:
    """The view's settings rows: the label in bold, the rest plain; the
    "...and N more" row muted."""
    items = []
    for index, row in enumerate(rows):
        label, sep, rest = row.partition(": ")
        if index < rc.SETTINGS_ROWS_SHOWN and sep:
            items.append(html.Li([html.Strong(label), sep + rest],
                                 className="small"))
        else:
            items.append(html.Li(row, className="small text-muted"))
    return items


# Each section of the view is drawn with Dash's icon for its heading.
_SECTION_ICONS = {
    rc.NO_RECORD_HEADING: "bi bi-exclamation-triangle-fill me-2",
    rc.INPUT_DIFFERS_HEADING: "bi bi-exclamation-triangle-fill me-2",
    rc.WATCHLIST_DIFFERS_HEADING: "bi bi-eye-fill me-2",
    rc.SETTINGS_DIFFER_HEADING: "bi bi-sliders me-2",
}


def _section_alert(level: str, heading: str, sentence: str,
                   rows) -> dbc.Alert:
    children = [html.I(className=_SECTION_ICONS.get(
                    heading, "bi bi-exclamation-triangle-fill me-2")),
                html.Strong(heading), " ", sentence]
    if heading == rc.SETTINGS_DIFFER_HEADING and rows:
        children.append(html.Ul(_settings_items(rows), className="mb-0 mt-2"))
    return dbc.Alert(children, color=level, className="mb-3")


def render_collision_body(view: "rc.CollisionView") -> html.Div:
    """The dialog's body for a ``CollisionView`` of the start plan.

    Kept as a pure function so it can be unit-tested without spinning up
    the Dash callback graph. Every sentence, the sections and their colours
    (danger for no run record or a different input, warning for a different
    watchlist or different settings), the settings rows and the option
    texts come from the view, which the API sends as it is; the fixed
    labels ("Output directory:", the three option names) are Dash's. The
    Continue item is drawn only when the view offers Continue
    (``view.can_continue``: a run record that records the same input,
    Correction R10).
    """
    if not view.found:
        # Should not normally render; defensive fallback.
        return html.Div(
            "No existing results were detected. You can safely start.",
            className="text-muted small",
        )

    body_children = []
    if view.notice:
        # A decision answered with a new description: say why the dialog is
        # shown again.
        body_children.append(dbc.Alert(
            [html.I(className="bi bi-arrow-repeat me-2"), view.notice],
            color="info", className="mb-3"))
    body_children.extend(
        _section_alert(level, heading, sentence, view.settings_rows)
        for level, heading, sentence in view.sections
    )
    subdir_chips = [
        dbc.Badge(
            name + "/",
            color="warning",
            text_color="dark",
            className="me-1 mb-1",
        )
        for name in view.found
    ]
    body_children.extend([
            html.P(
                [
                    html.Strong("Output directory:"),
                    html.Code(
                        view.outdir,
                        className="ms-2",
                        style={"wordBreak": "break-all"},
                    ),
                ],
                className="mb-2",
            ),
            html.P(
                "The following result subdirectories already contain "
                "files from a previous run:",
                className="mb-2",
            ),
            html.Div(subdir_chips, className="mb-3"),
            html.Hr(),
            html.P(
                [
                    html.Strong("What would you like to do?"),
                ],
                className="mb-2",
            ),
            html.Ul(
                [
                    html.Li(
                        [
                            html.Strong("Move existing & start fresh"),
                            " -- ",
                        ] + _with_code(view.archive_text, rc.ARCHIVE_FOLDER),
                        className="mb-2",
                    ),
                ]
                + (
                    [
                        html.Li(
                            [
                                html.Strong("Continue (resume)"),
                                " -- ",
                            ] + _with_code(view.resume_text, rc.RESUME_FLAG),
                            className="mb-2",
                        ),
                    ]
                    if view.resume_text is not None
                    else []
                )
                + [
                    html.Li(
                        [
                            html.Strong("Cancel"),
                            " -- ",
                            view.cancel_text,
                        ]
                    ),
                ],
                className="mb-0",
            ),
        ])
    return html.Div(body_children)
