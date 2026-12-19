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

The gates are what a rendered page goes through. A page can also post to a
worker callback directly, with the request Store's value in the request
body, so the refusal is enforced again where Dash starts the job:
``ReapingDiskcacheManager.call_job_fn`` (``app/utils/background_manager.py``)
calls ``refuse_remote_job`` in the main process, inside the request, and no
job starts for a page from another computer unless it is one of
``READ_ONLY_BACKGROUND_JOBS`` (round-3 review, C1).
"""

from typing import Any, Callable, Optional, Sequence, Tuple
from uuid import uuid4

from dash import Input, Output, State, no_update
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.config_follow import remote_refusal

Refusal = Tuple[str, str, str]

#: The background jobs a page from another computer may start, because
#: they change nothing on this machine: each renders, looks up or checks.
#: Keyed by the callback function's module and name. Every other job is
#: refused at its start for such a page.
READ_ONLY_BACKGROUND_JOBS = {
    "nanometa_live.app.tabs.watchlist_tab.lookup_species":
        "looks a name up at NCBI and GTDB and fills the add form",
    "nanometa_live.app.tabs.main_tab.update_main_results":
        "renders the Organisms page from the loaded reports",
    "nanometa_live.app.tabs.config_tab.populate_pipeline_branch_options":
        "lists the pipeline repository's branches",
    "nanometa_live.app.tabs.preparation_tab.verify_bundle_worker":
        "the non-mutating dry run of an import (BundleManager.verify_bundle)",
    "nanometa_live.app.tabs.qc_tab.update_qc_stats":
        "renders the QC lines from the loaded statistics",
    "nanometa_live.app.callbacks.startup.check_internet_on_startup":
        "probes connectivity and reports it",
}
# Not read-only, and so refused for a page from another computer: the
# readiness worker of "Check Everything" (update_readiness_state) builds a
# genome manager for the genome folder of the configuration the page
# sends, which creates folders there and can save genome metadata or run
# makeblastdb (round-4 review, N2). Such a page still receives the readiness
# service's periodic result, which its tick never computes itself.


def job_name(fn) -> str:
    """The name a background job is known by: its module and function."""
    return f"{getattr(fn, '__module__', '')}.{getattr(fn, '__name__', '')}"


def changing_job_names(names) -> set:
    """The job names among ``names`` that are not read-only."""
    return {name for name in names if name not in READ_ONLY_BACKGROUND_JOBS}


def refuse_remote_job(name: Optional[str]) -> None:
    """Raise ``PreventUpdate`` when the request starting job ``name`` comes
    from a page on another computer and the job is not read-only. A job
    whose name is unknown is refused too."""
    if name in READ_ONLY_BACKGROUND_JOBS:
        return
    if remote_refusal():
        import logging
        logging.getLogger(__name__).warning(
            "Refused to start background job %s for a page from another "
            "computer", name)
        raise PreventUpdate


def register_request_gate(app, *, button: Any, request: Any,
                          refusal_outputs: Sequence[Output],
                          refuse_with: Callable[[Refusal], Sequence[Any]],
                          disable: bool = True,
                          busy: Optional[State] = None,
                          accept: Optional[Callable[[Any], Any]] = None,
                          refuse: Optional[Callable[[], Optional[Refusal]]] = None):
    """Register the gate of one changing job and return its function.

    ``button`` is the id whose ``n_clicks`` asks for the job, ``request``
    the Store id the worker takes as its only Input. ``refusal_outputs``
    (each ``allow_duplicate``) receive ``refuse_with(refused)`` for a page
    from another computer. With ``disable`` the gate sets the button's
    ``disabled`` with the request (not for a pattern-matching ALL button,
    whose disabled state cannot be a running output). ``busy`` is a State
    that is truthy while a job of this kind runs. ``accept(n_clicks)``
    gives the request's value, a mapping (None: not a real click); by
    default it is the click count. A ``request_id`` that never repeats is
    added: Dash names a job by its arguments, the click count starts again
    with a page that is loaded again, and a job of an equal name would be
    answered with the result an earlier page left uncollected.
    ``refuse()``, asked in the main process for a page on this machine,
    gives a refusal (title, sentence, level) the action has for a reason of
    its own (an import during an analysis), stated as a page from another
    computer is; None lets the job start.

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
        if not refused and refuse is not None:
            refused = refuse()
        if refused:
            values = tuple(refuse_with(refused))
            return values + (no_update,) + ((no_update,) if disable else ())
        payload = accept(n_clicks) if accept is not None else n_clicks
        if payload is None:
            raise PreventUpdate
        payload = {**(payload if accept else {"clicks": payload}),
                   "request_id": uuid4().hex}
        return tuple(quiet) + (payload,) + ((True,) if disable else ())

    return gate
