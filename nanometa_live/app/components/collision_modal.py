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

from typing import List

import dash_bootstrap_components as dbc
from dash import html

# The dialog's sentences have one definition, in the start plan's view model
# (read at call time, so the two cannot drift).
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


def _settings_items(settings_diff) -> list:
    """The settings rows of the view model: the label in bold, the rest plain;
    the "...and N more" row muted."""
    items = []
    for index, row in enumerate(rc.settings_rows(settings_diff)):
        label, sep, rest = row.partition(": ")
        if index < rc.SETTINGS_ROWS_SHOWN and sep:
            items.append(html.Li([html.Strong(label), sep + rest],
                                 className="small"))
        else:
            items.append(html.Li(row, className="small text-muted"))
    return items


def render_collision_body(
    outdir: str,
    found: List[str],
    input_match: object = None,
    has_metadata: bool = True,
    watchlist_match: object = None,
    realtime: bool = False,
    settings_diff: object = None,
) -> html.Div:
    """Return the body children for the modal given the detection result.

    Kept as a pure function so it can be unit-tested without spinning
    up the Dash callback graph.

    ``input_match`` reflects the prior-run input fingerprint:
        * True  -- the new input matches the previous run; resume is safe.
        * False -- the new input differs; warn loudly because resuming
                   would mix unrelated data.
        * None  -- no prior fingerprint on disk; stay neutral.

    ``has_metadata`` is False when the folder holds result-shaped data but
    no ``.nanometa.run.json`` -- i.e. data this app did not create. Resuming
    over foreign data is meaningless and risks clobbering it, so the caller
    hides the Resume button and this function shows a distinct red warning.

    ``watchlist_match`` compares the currently enabled watchlist to the one
    recorded by the prior run: False adds an amber caution that the same
    data would be screened against a different organism set (finding C10);
    True or None (no record) adds nothing. It never blocks -- the data is
    still the same data.

    ``settings_diff`` is the list of ``(label, prior, current)`` analysis
    settings that changed since the run that wrote this folder. A non-empty
    list adds an amber caution naming them: continuing would append batches
    classified under settings the existing reports were not, and nothing in
    the resulting cumulative report records which rows came from which
    (round-5 drills, C11). Empty or None adds nothing.
    """
    if not found:
        # Should not normally render; defensive fallback.
        return html.Div(
            "No existing results were detected. You can safely start.",
            className="text-muted small",
        )

    mismatch_banner = None
    if not has_metadata:
        # Foreign data: not produced by Nanometa Live (no run metadata).
        mismatch_banner = dbc.Alert(
            [
                html.I(className="bi bi-exclamation-triangle-fill me-2"),
                html.Strong(rc.NO_RECORD_HEADING),
                " ",
                rc.NO_RECORD_SENTENCE,
            ],
            color="danger",
            className="mb-3",
        )
    elif input_match is False:
        mismatch_banner = dbc.Alert(
            [
                html.I(
                    className="bi bi-exclamation-triangle-fill me-2"
                ),
                html.Strong(rc.INPUT_DIFFERS_HEADING),
                " ",
                rc.INPUT_DIFFERS_SENTENCE,
            ],
            color="danger",
            className="mb-3",
        )

    watchlist_banner = None
    if has_metadata and watchlist_match is False:
        watchlist_banner = dbc.Alert(
            [
                html.I(className="bi bi-eye-fill me-2"),
                html.Strong(rc.WATCHLIST_DIFFERS_HEADING),
                " ",
                rc.WATCHLIST_DIFFERS_SENTENCE,
            ],
            color="warning",
            className="mb-3",
        )

    settings_banner = None
    if has_metadata and settings_diff:
        rows = _settings_items(settings_diff)
        settings_banner = dbc.Alert(
            [
                html.I(className="bi bi-sliders me-2"),
                html.Strong(rc.SETTINGS_DIFFER_HEADING),
                " ",
                rc.SETTINGS_DIFFER_SENTENCE,
                html.Ul(rows, className="mb-0 mt-2"),
            ],
            color="warning",
            className="mb-3",
        )

    subdir_chips = [
        dbc.Badge(
            name + "/",
            color="warning",
            text_color="dark",
            className="me-1 mb-1",
        )
        for name in found
    ]

    body_children = []
    if mismatch_banner is not None:
        body_children.append(mismatch_banner)
    if watchlist_banner is not None:
        body_children.append(watchlist_banner)
    if settings_banner is not None:
        body_children.append(settings_banner)
    body_children.extend([
            html.P(
                [
                    html.Strong("Output directory:"),
                    html.Code(
                        outdir,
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
                        ] + _with_code(rc.ARCHIVE_TEXT, rc.ARCHIVE_FOLDER),
                        className="mb-2",
                    ),
                ]
                + (
                    [
                        html.Li(
                            [
                                html.Strong("Continue (resume)"),
                                " -- ",
                            ] + _with_code(rc.resume_text(realtime),
                                           rc.RESUME_FLAG),
                            className="mb-2",
                        ),
                    ]
                    if has_metadata
                    else []
                )
                + [
                    html.Li(
                        [
                            html.Strong("Cancel"),
                            " -- ",
                            rc.CANCEL_TEXT,
                        ]
                    ),
                ],
                className="mb-0",
            ),
        ])
    return html.Div(body_children)
