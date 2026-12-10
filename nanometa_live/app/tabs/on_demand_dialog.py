"""The Organisms tab's on-demand validation dialog (plan 4g, Task 10).

Opening it asks whether a validation of the organism may run and shows why
not; Start asks again in the application's process (a gate), which alone
knows the live watchlist and the loaded database, and writes everything the
background worker needs into ``on-demand-validation-request``. The worker
holds the validation lock as ``dash`` and runs the engine the ``/v2`` job
runs. Refusals and outcomes are ``viewmodels/on_demand.py``'s words, which
name no path.

Cancel is a request written beside the lock (``ask_cancel``), never Dash's
``cancel=``: that kills the worker, and a killed worker leaves its Nextflow
running. Closing the dialog leaves the validation running, and opening it
again shows the one that runs. The page that started a validation receives
the worker's progress and outcome (``on-demand-validation-mine``); any other
page knows it from the lock, and looks every two seconds whether it ended.

Cancel ends a validation started from Dash. One started from ``/v2`` is
shown with where it was started, and is cancelled there.
"""

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple, Union

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, html, no_update
from dash.exceptions import PreventUpdate

from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.tabs.main_tab_helpers import (
    line_figures, render_validation_results_card)
from nanometa_live.app.tabs.preparation_stage_runs import announce_finished
from nanometa_live.app.utils.config_follow import (
    config_service, refusal_alert, remote_refusal, toast_message)
from nanometa_live.app.utils.outdir_resolution import (
    resolve_outdir_for_fingerprint)
from nanometa_live.app.utils.validation_worker import (
    cancel_when_started, validation_processes)
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_taxids_are_ncbi)
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import on_demand_validator as engine
from nanometa_live.core.workflow.validation_lock import (
    UNNAMED, RunningValidation, ValidationBusy, ask_cancel, running_sentence,
    running_validation, validation_lock)
from nanometa_live.core.workflow.validation_models import (
    ValidationCancelled, ValidationFailed, ValidationOutcome, ValidationTarget)
from nanometa_live.viewmodels import on_demand as words
from nanometa_live.viewmodels.organisms import ALL_SAMPLES, gather_organisms
from nanometa_live.viewmodels.preparation_genomes import cache_dir_of

logger = logging.getLogger(__name__)

HOLDER = "dash"

HIDDEN = {"display": "none"}
SHOWN = {"display": "block"}
INLINE = {"display": "inline-block"}

READY = "Ready to start validation. Click 'Start Validation' to begin."
STARTING = "Starting the validation..."
RUNNING = ("An on-demand validation of {organism} is running. One validation "
           "runs at a time.")
RUNNING_IN_V2 = (
    "An on-demand validation of {organism}, started from the new interface "
    "(/v2), is running. Wait for it to end, or cancel it there.")
CANCELLING = "Cancelling..."
NONE_RUNNING = "No on-demand validation is running."
CANCEL_NOT_WRITTEN = (
    "The cancel could not be asked for; the validation is still running.")
ENDED = ("The validation that was running has ended. A result it gave is on "
         "the organism's card.")
LEFT_RUNNING_TITLE = "Validation still running"
LEFT_RUNNING = (
    "The validation of {organism} continues. Press Validate on an organism "
    "to see it or to cancel it.")
FINISHED_TITLE = "On-demand validation"
FAILED = "Validation failed: {sentence}"
UNEXPECTED = "The validation failed ({kind}; see the log)."


# --------------------------------------------------------------------------- #
# What runs
# --------------------------------------------------------------------------- #

def _config_of(tab_config: Optional[Mapping[str, Any]],
               status: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The configuration service's configuration over the results folder the
    page shows, which is the one validated."""
    return dict(config_service().effective_config(dict(status or {})),
                results_output_directory=resolve_outdir_for_fingerprint(
                    tab_config))


def _data_dir(config: Mapping[str, Any]) -> Path:
    return Path(NanometaPaths.from_config(dict(config)).data_dir)


def _running(app, config: Mapping[str, Any],
             request: Optional[Mapping[str, Any]]
             ) -> Optional[RunningValidation]:
    """The validation that runs, or the one this application's worker has
    started and that does not hold the lock yet. That one is named when this
    page asked for it (``request``)."""
    running = running_validation(_data_dir(config))
    if running is None and validation_processes(app):
        asked = ((request or {}).get("target") or {}).get("name")
        running = RunningValidation(asked or UNNAMED, HOLDER, None, False)
    return running


def _cancellable(running: Optional[RunningValidation]) -> bool:
    return (running is not None and running.holder == HOLDER
            and not running.orphaned)


# --------------------------------------------------------------------------- #
# What is asked for
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Asked:
    """The answer to "may this organism be validated now": the target, or
    why not, with the reads its row shows when they were read."""
    target: Optional[ValidationTarget] = None
    refusal: Optional[words.RunRefusal] = None
    reads: Optional[int] = None


def _ask(config: Mapping[str, Any], status: Optional[Mapping[str, Any]],
         chosen: Mapping[str, Any], method: str, own: Optional[str]) -> Asked:
    refused = words.refusal(config, status, target=None, own=own)
    if refused is not None:
        return Asked(refusal=refused)
    sample, taxid = chosen.get("sample"), int(chosen["taxid"])
    view = gather_organisms(config=config, sample=sample,
                            main_dir=config["results_output_directory"])
    reads = next((r.reads for r in view.rows if r.taxid == taxid), None)
    target = words.resolve_target(view, config, taxid, sample=sample,
                                  method=method,
                                  entry_id=chosen.get("entry_id") or None)
    if isinstance(target, words.RunRefusal):
        return Asked(refusal=target, reads=reads)
    refused = words.refusal(config, status, target=target, own=own)
    return Asked(target=target, refusal=refused, reads=reads)


def _as_asked(chosen: Mapping[str, Any], asked: Asked) -> Dict[str, Any]:
    """``chosen`` with the name and the reads its row shows."""
    return dict(chosen, reads=asked.reads, name=(
        asked.target.name if asked.target else chosen.get("name")))


def ask(app, config: Mapping[str, Any], status: Optional[Mapping[str, Any]],
        chosen: Mapping[str, Any], method: str) -> Asked:
    """Whether ``chosen`` may be validated now, in the application's process.
    Never raises."""
    try:
        starting = _running(app, config, None)
        # A worker that does not hold the lock yet is not in the lock's
        # record, so it is named to the question.
        own = (starting.organism if starting is not None
               and running_validation(_data_dir(config)) is None else None)
        return _ask(config, status, chosen, method, own)
    except Exception as exc:
        logger.error("On-demand validation: the request could not be judged",
                     exc_info=True)
        return Asked(refusal=words.RunRefusal(
            "unexpected", words.UNEXPECTED_TITLE,
            words.UNEXPECTED.format(kind=type(exc).__name__)))


# --------------------------------------------------------------------------- #
# What the dialog shows
# --------------------------------------------------------------------------- #

def _refused(refusal: words.RunRefusal):
    return refusal_alert((refusal.title, refusal.sentence, "warning"))


def _organism_card(chosen: Mapping[str, Any]):
    """The organism Start would validate."""
    reads = chosen.get("reads")
    badges = [dbc.Badge(f"Taxid: {chosen['taxid']}", color="secondary",
                        className="me-2")]
    if reads is not None:
        badges.append(dbc.Badge(f"{reads:,} reads", color="primary",
                                className="me-2"))
    badges.append(dbc.Badge(
        f"Sample: {chosen.get('sample') or ALL_SAMPLES}", color="info"))
    return dbc.Card(dbc.CardBody([html.H5(chosen.get("name") or "",
                                          className="mb-2"),
                                  html.Div(badges)]), className="mb-3")


#: The outputs ``_shown`` gives, as (component, property).
DIALOG = (
    ("validation-target-info", "children"),
    ("validation-status-text", "children"),
    ("validation-results-section", "children"),
    ("validation-results-section", "style"),
    ("start-on-demand-validation", "style"),
    ("on-demand-validation-controls", "style"),
    ("on-demand-validation-running", "children"),
    ("validation-cancel-status", "children"),
    ("cancel-on-demand-validation", "disabled"),
    ("on-demand-validation-follow", "disabled"),
)


def _dialog_outputs():
    return [Output(i, p, allow_duplicate=True) for i, p in DIALOG]


def _shown(info, status, *, start: bool = False, controls: bool = False,
           running: str = "", follow: bool = False, cancel_status: Any = "",
           results: Tuple[Any, Any] = ([], HIDDEN)) -> tuple:
    """The values of ``DIALOG``."""
    return (info, status, *results, INLINE if start else HIDDEN,
            SHOWN if controls else HIDDEN, running, cancel_status,
            no_update if cancel_status is no_update else False, not follow)


def _shown_mine(running: RunningValidation, chosen: Mapping[str, Any]
                ) -> tuple:
    """The dialog of the page that started the running validation, whose
    organism is ``chosen``: the progress it was sent stays."""
    return _shown(_organism_card(chosen), no_update, controls=True,
                  running=RUNNING.format(organism=running.organism),
                  cancel_status=no_update, results=(no_update, no_update))


def _shown_running(running: RunningValidation) -> tuple:
    """The dialog of a page that did not start the running validation."""
    if running.orphaned:
        sentence = running_sentence(running)
    else:
        sentence = (RUNNING if _cancellable(running) else RUNNING_IN_V2
                    ).format(organism=running.organism)
    return _shown(dbc.Alert(sentence, color="info"), "",
                  controls=_cancellable(running), follow=True)


def _shown_for(app, config, status, chosen, before: Optional[str] = None
               ) -> tuple:
    """The dialog for an organism when no validation runs. ``before`` is said
    ahead of whether it can start. Which method is chosen does not decide
    that; Start asks with the one chosen."""
    asked = ask(app, config, status, chosen, words.METHODS[0].value)
    said = [html.P(before)] if before else []
    said.append(_refused(asked.refusal) if asked.refusal else READY)
    return _shown(_organism_card(_as_asked(chosen, asked)),
                  said if len(said) > 1 else said[0],
                  start=asked.refusal is None)


# --------------------------------------------------------------------------- #
# The worker
# --------------------------------------------------------------------------- #

def run_request(request: Mapping[str, Any], say: Callable[[str], None]
                ) -> Union[ValidationOutcome, Tuple[str, str]]:
    """Run the validation a gate asked for, in the worker: its outcome, or
    (sentence, level) when it gave none. What it knows of the watchlist and
    the database is in ``request``: both are empty in this process."""
    config = request["config"]
    target = ValidationTarget(**request["target"])
    ncbi = bool(request["taxids_are_ncbi"])
    before = words.genome_stamp(config, target, taxids_are_ncbi=ncbi)
    try:
        with validation_lock(_data_dir(config), holder=HOLDER,
                             organism=target.name) as held:
            # Asked again under the lock. The backend cannot be asked from
            # this process; the analysis' own lock says whether one runs.
            refusal = words.conflict_refusal(config, None)
            if refusal is not None:
                return refusal.sentence, "warning"
            outcome = engine.OnDemandValidator(
                config["results_output_directory"],
                cache_dir=cache_dir_of(config), taxids_are_ncbi=ncbi,
            ).validate(target, dict(config), held=held,
                       cancelled=held.cancel_asked, say=say)
    except ValidationBusy as busy:
        return busy.sentence, "warning"
    except ValidationCancelled:
        return words.CANCELLED, "info"
    except ValidationFailed as failed:
        return FAILED.format(sentence=failed.sentence), "danger"
    except Exception as exc:
        logger.error("The on-demand validation failed", exc_info=True)
        return UNEXPECTED.format(kind=type(exc).__name__), "danger"
    finally:
        # A watched organism's genome went into the cache the pages count;
        # another's is kept apart from it.
        if (target.entry is not None and words.genome_stamp(
                config, target, taxids_are_ncbi=ncbi) != before):
            announce_finished("the genome of an on-demand validation")
    return outcome


def _worker_answer(request: Mapping[str, Any], said) -> tuple:
    """(status, results, their style, the outcome for the main process)."""
    card = None
    if isinstance(said, tuple):
        sentence, level = said
    else:
        sample = request["target"].get("sample")
        stated = words.outcome_words(said, sample)
        sentence, level = stated.sentence, stated.level
        line = words.outcome_line(said, sample)
        figures = line_figures(line) if line is not None else None
        card = render_validation_results_card(figures) if figures else None
    return (dbc.Alert(sentence, color=level, className="mt-2 py-2"),
            card or [], SHOWN if card else HIDDEN,
            {"sentence": sentence, "level": level,
             "clicks": request.get("clicks")})


# --------------------------------------------------------------------------- #
# The callbacks
# --------------------------------------------------------------------------- #

def _pressed() -> Optional[Dict[str, Any]]:
    """The id of the Validate button that was pressed, or None: Dash also
    fires the callback when cards are added, with nothing pressed."""
    pressed = dash.ctx.triggered_id
    if (not isinstance(pressed, dict) or not pressed.get("taxid")
            or not dash.ctx.triggered or not dash.ctx.triggered[0].get("value")):
        return None
    return pressed


def _register_open(app):
    @app.callback(
        [Output("on-demand-validation-modal", "is_open"),
         Output("on-demand-validation-target", "data")] + _dialog_outputs(),
        Input({"type": "on-demand-validate", "taxid": dash.ALL,
               "name": dash.ALL, "entry_id": dash.ALL}, "n_clicks"),
        State("selected-sample", "data"),
        State("app-config", "data"),
        State("backend-status", "data"),
        State("on-demand-validation-mine", "data"),
        State("on-demand-validation-request", "data"),
        prevent_initial_call=True,
    )
    def open_validation_modal(_clicks, sample, tab_config, status, mine,
                              request):
        """Open the dialog for the pressed card's organism, or for the
        validation that runs."""
        pressed = _pressed()
        if pressed is None:
            raise PreventUpdate
        chosen = {"taxid": pressed["taxid"], "name": pressed.get("name"),
                  "entry_id": pressed.get("entry_id") or None,
                  "sample": None if sample in (None, "", ALL_SAMPLES, "all")
                  else sample}
        config = _config_of(tab_config, status)
        running = _running(app, config, request)
        if running is None:
            shown = _shown_for(app, config, status, chosen)
        elif mine and request:
            # The organism that runs is the dialog's again, whichever card
            # was pressed: its outcome comes here, and Start is then its.
            chosen = request["chosen"]
            shown = _shown_mine(running, chosen)
        else:
            shown = _shown_running(running)
        return (True, chosen, *shown)

    @app.callback(
        _dialog_outputs(),
        Input("on-demand-validation-follow", "n_intervals"),
        State("on-demand-validation-modal", "is_open"),
        State("on-demand-validation-target", "data"),
        State("app-config", "data"),
        State("backend-status", "data"),
        State("on-demand-validation-request", "data"),
        prevent_initial_call=True,
    )
    def follow_running_validation(_tick, is_open, chosen, tab_config, status,
                                  request):
        """While the dialog shows a validation this page did not start, look
        whether it ended."""
        if not is_open or not chosen:
            return [no_update] * (len(DIALOG) - 1) + [True]
        config = _config_of(tab_config, status)
        if _running(app, config, request) is not None:
            raise PreventUpdate
        return _shown_for(app, config, status, chosen, before=ENDED)


def _register_start(app):
    @app.callback(
        Output("validation-status-text", "children", allow_duplicate=True),
        Output("validation-results-section", "style", allow_duplicate=True),
        Output("on-demand-validation-request", "data"),
        Output("start-on-demand-validation", "disabled", allow_duplicate=True),
        Output("on-demand-validation-running", "children",
               allow_duplicate=True),
        Input("start-on-demand-validation", "n_clicks"),
        State("start-on-demand-validation", "disabled"),
        State("on-demand-validation-target", "data"),
        State("on-demand-method-select", "value"),
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def request_on_demand_validation(n_clicks, disabled, chosen, method,
                                     tab_config, status):
        """Main-process gate in front of the worker, which serves no request
        and whose watchlist and database profile are empty: it refuses a page
        from another computer (C14) and anything that may not run, and writes
        the organism, its watched entry and the profile for the worker."""
        if not n_clicks or disabled or not chosen:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return (refusal_alert(refused),) + (no_update,) * 4
        config = _config_of(tab_config, status)
        asked = ask(app, config, status, chosen, str(method or ""))
        if asked.refusal is not None:
            return (_refused(asked.refusal), HIDDEN) + (no_update,) * 3
        request = {"clicks": n_clicks, "target": asdict(asked.target),
                   "chosen": _as_asked(chosen, asked), "config": config,
                   "taxids_are_ncbi": loaded_database_taxids_are_ncbi()}
        return (STARTING, HIDDEN, request, True,
                RUNNING.format(organism=asked.target.name))

    @app.callback(
        Output("validation-status-text", "children", allow_duplicate=True),
        Output("validation-results-section", "children", allow_duplicate=True),
        Output("validation-results-section", "style", allow_duplicate=True),
        Output("on-demand-validation-finished", "data"),
        Input("on-demand-validation-request", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("validation-status-text", "children",
                         allow_duplicate=True)],
        # ``mine``: this page receives the progress and the outcome.
        running=[
            (Output("on-demand-validation-mine", "data"), True, False),
            (Output("start-on-demand-validation", "disabled"), True, False),
            (Output("start-on-demand-validation", "style"), HIDDEN, INLINE),
            (Output("on-demand-method-select", "disabled"), True, False),
            (Output("on-demand-validation-controls", "style"), SHOWN, HIDDEN),
            (Output("cancel-on-demand-validation", "disabled"), False, False),
            (Output("validation-cancel-status", "children"), "", ""),
        ],
        prevent_initial_call=True,
    )
    def run_on_demand_validation(set_progress, request):
        """The validation, in a process of its own (``run_request``)."""
        if not request:
            raise PreventUpdate

        def say(text):
            try:
                set_progress((text,))
            except Exception as exc:    # a progress line is not the result
                logger.debug("Progress was not shown: %s", exc)

        return _worker_answer(request, run_request(request, say))


def _register_cancel_and_close(app):
    @app.callback(
        Output("validation-cancel-status", "children", allow_duplicate=True),
        Output("cancel-on-demand-validation", "disabled", allow_duplicate=True),
        Input("cancel-on-demand-validation", "n_clicks"),
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def cancel_on_demand_validation(n_clicks, tab_config, status):
        """Ask the running validation to stop: it ends its Nextflow itself
        and then says so. Nothing is killed here."""
        if not n_clicks:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update
        data_dir = _data_dir(_config_of(tab_config, status))
        running = running_validation(data_dir)
        if running is None:
            # The worker may not hold the lock yet; it is asked once it does.
            if cancel_when_started(app, data_dir):
                return CANCELLING, True
            return NONE_RUNNING, no_update
        if not _cancellable(running):
            return (running_sentence(running) if running.orphaned else
                    RUNNING_IN_V2.format(organism=running.organism)), no_update
        if not ask_cancel(data_dir):
            return CANCEL_NOT_WRITTEN, no_update
        return CANCELLING, True

    @app.callback(
        Output("on-demand-validation-modal", "is_open", allow_duplicate=True),
        Input("close-on-demand-validation", "n_clicks"),
        prevent_initial_call=True,
    )
    def close_validation_modal(n_clicks):
        """Close the dialog; a running validation goes on."""
        if not n_clicks:
            raise PreventUpdate
        return False

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        Input("on-demand-validation-modal", "is_open"),
        State("app-config", "data"),
        State("backend-status", "data"),
        State("on-demand-validation-request", "data"),
        prevent_initial_call=True,
    )
    def say_left_running(is_open, tab_config, status, request):
        """However the dialog was closed (Close, its cross, Escape), say that
        the validation it can cancel goes on."""
        if is_open:
            raise PreventUpdate
        running = _running(app, _config_of(tab_config, status), request)
        if not _cancellable(running):
            raise PreventUpdate
        return toast_message(LEFT_RUNNING_TITLE, LEFT_RUNNING.format(
            organism=running.organism), "info")

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        Input("on-demand-validation-finished", "data"),
        State("on-demand-validation-modal", "is_open"),
        prevent_initial_call=True,
    )
    def say_finished(finished, is_open):
        """The outcome as a toast when the dialog that states it is closed."""
        if not finished or is_open:
            raise PreventUpdate
        return toast_message(FINISHED_TITLE, finished["sentence"],
                             finished["level"])


def register_on_demand_dialog(app):
    """Register the dialog's callbacks (called by ``register_main_callbacks``)."""
    _register_open(app)
    _register_start(app)
    _register_cancel_and_close(app)
