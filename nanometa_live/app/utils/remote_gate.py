"""Main-process gates in front of the background jobs that change something.

A page from another computer can look but not change anything (Correction
C14 of plan 4b, confirmed and extended by the project owner on 2026-12-03).
``remote_refusal`` can answer only where a Flask request is being served,
and a ``background=True`` worker serves none, so a changing job does not
start from its button: it starts from a request Store, which a gate
registered here writes only for a page on this machine. A refusal is stated
on the outputs the action already uses, and nothing is written to the
Store, so no job is dispatched.

The gate also keeps a second click from asking for a second job while the
first request is answered: it disables the button together with the request
(the worker's ``running=`` clause keeps it disabled and enables it again when
the job ends, whatever the job answers), and it ignores a click that arrives
from a disabled button or while ``busy`` says a job of the kind is running.
dash-renderer applies only the newest answer of a callback, so two clicks
inside one round trip write the Store once.
"""

from typing import Any, Callable, Optional, Sequence, Tuple

from dash import Input, Output, State, no_update
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.config_follow import remote_refusal

Refusal = Tuple[str, str, str]


def register_request_gate(app, *, button: Any, request: Any,
                          refusal_outputs: Sequence[Output],
                          refuse_with: Callable[[Refusal], Sequence[Any]],
                          disable: bool = True,
                          busy: Optional[State] = None,
                          accept: Optional[Callable[[Any], Any]] = None):
    """Register the gate of one changing job and return its function.

    ``button`` is the id whose ``n_clicks`` asks for the job, ``request``
    the Store id the worker takes as its only Input. ``refusal_outputs``
    (each ``allow_duplicate``) receive ``refuse_with(refused)`` for a page
    from another computer. With ``disable`` the gate sets the button's
    ``disabled`` with the request (not for a pattern-matching ALL button,
    whose disabled state cannot be a running output). ``busy`` is a State
    that is truthy while a job of this kind runs. ``accept(n_clicks)``
    gives the request's value (None: not a real click); by default the
    click count.

    The function answers ``(*refusal values, request[, disabled])``.
    """
    outputs = list(refusal_outputs) + [Output(request, "data")]
    states = []
    if disable:
        outputs.append(Output(button, "disabled", allow_duplicate=True))
        states.append(State(button, "disabled"))
    if busy is not None:
        states.append(busy)
    quiet = [no_update] * len(refusal_outputs)

    @app.callback(*outputs, Input(button, "n_clicks"), *states,
                  prevent_initial_call=True)
    def gate(n_clicks, *held):
        if not n_clicks or any(held):
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            values = tuple(refuse_with(refused))
            return values + (no_update,) + ((no_update,) if disable else ())
        payload = accept(n_clicks) if accept is not None else n_clicks
        if payload is None:
            raise PreventUpdate
        return tuple(quiet) + (payload,) + ((True,) if disable else ())

    return gate
