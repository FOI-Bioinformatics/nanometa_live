"""Acknowledging an alert in the Dash interface.

One callback in the browser and three in the main process:

- ``assets/acknowledge_client.js`` takes the buttons of the alert cards and
  of the Pathogen Report dialog and writes the click, with what the control
  showed, to the Store ``acknowledge-request``.
- ``acknowledge_alert`` answers that Store, its only Input, so a render of
  the panel (which adds buttons) cannot discard an answer. It decides with
  the same functions as the API (``viewmodels/acknowledgements.py``): the
  session's configuration and status, the verdict and the panel of that
  verdict's hits, all read in the request. A page from another computer is
  refused (C14).
- ``follow_acknowledgements`` makes an open tab follow an acknowledgement
  made elsewhere. It compares the log's stamp with the one in the tab's
  ``acknowledgements-seen`` Store: one ``os.stat`` per polling tick, and at
  once on ``acknowledgements-announced`` (written by ``sse_client.js``). The
  alert panel and the open dialog take ``acknowledgements-seen`` as an Input.
- ``render_dialog_acknowledgement`` states the acknowledgement of the alert
  the open dialog is about, and shows its button only where the alert can be
  acknowledged.

What a tab has rendered is held in its own Stores, never in this module.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

from dash import (
    ALL, ClientsideFunction, Input, Output, State, no_update)
from dash.exceptions import PreventUpdate

from nanometa_live.app.components.acknowledge import (
    ACK_BUTTON, identity_from_text, identity_text)
from nanometa_live.app.tabs.dashboard_helpers import (
    _fingerprint_marks_dir_seen)
from nanometa_live.app.utils.config_follow import notification, remote_refusal
from nanometa_live.app.utils.outdir_resolution import (
    resolve_outdir_for_fingerprint)
from nanometa_live.core.workflow.acknowledgements import log_stamp, read_log
from nanometa_live.viewmodels import acknowledgements as va
from nanometa_live.viewmodels.alerts import (
    ActionHit, AlertPanel, EntryIdentity, entry_identity, gather_alert_panel)
from nanometa_live.viewmodels.verdict import gather_verdict

logger = logging.getLogger(__name__)

#: The dialog's button (named in ``assets/acknowledge_client.js`` too).
DIALOG_BUTTON = "pathogen-modal-acknowledge"
#: The title of an answer that left a line on disk, now or earlier.
ACKNOWLEDGED = "Alert acknowledged"
#: The title of one answer to several clicks of which some left a line.
NOT_ALL_RECORDED = "Not every alert was recorded"
_HIDDEN = {"display": "none"}

#: The organism a click was about (None when it is no alert now), and the
#: answer.
Decision = Tuple[Optional[str], va.AckOutcome]


# --------------------------------------------------------------------------- #
# The decision
# --------------------------------------------------------------------------- #

def _session(tab_config: Optional[Mapping[str, Any]]
             ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(configuration, backend status) of the session: the configuration
    service's. A tab's copy is used only when no service is registered."""
    from nanometa_live.api.config_service import get_config_service

    service = get_config_service()
    if service is None:
        return dict(tab_config or {}), {}
    status = service.backend_status()
    return service.effective_config(status), status


def alerting_entries(tab_config: Optional[Mapping[str, Any]]
                     ) -> FrozenSet[EntryIdentity]:
    """The watched entries whose alerts are raised by the session's results
    now, for a star that switches one off. None is named when the results
    cannot be read. Never raises."""
    try:
        config, status = _session(tab_config)
        result = gather_verdict(
            config=config, status=status, dir_seen=False,
            validation_has_results=False, available_samples=None)
        return frozenset(entry_identity(hit.get("taxid"), hit.get("db_taxid"))
                         for hit in result.dangerous)
    except Exception as exc:  # noqa: BLE001 - the change is not stopped by it
        logger.warning("The raised alerts could not be read for a watch "
                       "star: %s", type(exc).__name__)
        return frozenset()


def _decide(backend_manager: Any, tab_config: Any, fingerprint: Any,
            clicks: List[Mapping[str, Any]]) -> List[Decision]:
    """The verdict of the session's results now, the panel of that verdict's
    hits, and the shared decision on them for each click. One load of the
    aggregate report."""
    config, status = _session(tab_config)
    result = gather_verdict(
        config=config, status=status,
        dir_seen=_fingerprint_marks_dir_seen(fingerprint),
        validation_has_results=False, available_samples=None)
    panel = gather_alert_panel(result, config)
    refusal = va.starting_refusal(status,
                                  va.transition_in_flight(backend_manager))
    if refusal is not None:
        return [(None, refusal)]
    results_dir = resolve_outdir_for_fingerprint(config)
    decisions: List[Decision] = []
    for click in clicks:
        identity = identity_from_text(click.get("entry"))
        outcome = va.acknowledge(
            results_dir=results_dir, shown_dir=click.get("results_dir"),
            identity=identity, reads=click.get("reads"), panel=panel,
            made_in="dash", verdict_state=result.descriptor.state,
            total_reads=result.total_reads)
        hit = va.hit_of(panel, identity)
        decisions.append((None if hit is None else hit.name, outcome))
    return decisions


# --------------------------------------------------------------------------- #
# The answer
# --------------------------------------------------------------------------- #

def _sentence(name: Optional[str], outcome: va.AckOutcome) -> str:
    """The outcome's sentence among others: it names its organism."""
    if name is None or name in outcome.sentence:
        return outcome.sentence
    return f"{name}: {outcome.sentence}"


def _toast(decisions: List[Decision]) -> Dict[str, Any]:
    """One toast for every click the request held, in their order, with the
    level of the worst outcome."""
    outcomes = [outcome for _name, outcome in decisions]
    failed = [o for o in outcomes if not o.ok]
    title = (ACKNOWLEDGED if not failed
             else va.NOT_RECORDED if len(failed) == len(outcomes)
             else NOT_ALL_RECORDED)
    level = ("info" if not failed
             else "danger" if any(o.code == "not_recorded" for o in failed)
             else "warning")
    sentences = ([outcomes[0].sentence] if len(outcomes) == 1
                 else [_sentence(*decision) for decision in decisions])
    return notification(title, " ".join(dict.fromkeys(sentences)), level)


# --------------------------------------------------------------------------- #
# The dialog
# --------------------------------------------------------------------------- #

def dialog_alert(panel: Optional[AlertPanel],
                 identity: Optional[EntryIdentity],
                 results_dir: str) -> Optional[Dict[str, Any]]:
    """What the dialog's Store holds of the ACTION REQUIRED alert the report
    is about; None when there is none. ``reads`` are the alert's, of all
    samples, whichever sample the report was opened for."""
    if panel is None or identity is None or identity == (None, None):
        return None
    hit = va.hit_of(panel, identity)
    if hit is None:
        return None
    return {"name": hit.name, "entry": identity_text(identity),
            "reads": hit.reads, "results_dir": results_dir}


def _dialog_hit(report_data: Any) -> Tuple[Optional[ActionHit], Any]:
    """(the alert the dialog's Store holds, its results folder);
    (None, None) when it holds none."""
    alert = report_data.get("alert") if isinstance(report_data, dict) else None
    if not isinstance(alert, dict):
        return None, None
    identity, reads = identity_from_text(alert.get("entry")), alert.get("reads")
    if identity is None or not isinstance(reads, int):
        return None, None
    return (ActionHit(name=str(alert.get("name") or ""), identity=identity,
                      threat_level="", reads=reads),
            alert.get("results_dir"))


def dialog_state(report_data: Any) -> Tuple[Optional[str], Optional[str],
                                            Dict[str, str]]:
    """(text, button label, button style) of the open dialog."""
    hit, folder = _dialog_hit(report_data)
    if hit is None:
        return None, None, _HIDDEN
    state = va.ack_state(hit, read_log(folder or ""),
                         now=datetime.now().astimezone())
    text = " ".join(filter(None, (va.alert_reads_text(hit), state.text)))
    return text, state.button, {} if state.can else _HIDDEN


# --------------------------------------------------------------------------- #
# The callbacks
# --------------------------------------------------------------------------- #

def register_acknowledge_callbacks(app, backend_manager) -> None:
    """The buttons, the follow and the dialog's line."""

    app.clientside_callback(
        ClientsideFunction("acknowledge", "request"),
        Output("acknowledge-request", "data"),
        Input({"type": ACK_BUTTON, "entry": ALL, "reads": ALL}, "n_clicks"),
        Input(DIALOG_BUTTON, "n_clicks"),
        # The folder each control was drawn from: the panel's Store is
        # written with the cards, the dialog's with the report.
        State("alert-panel-dir", "data"),
        State("pathogen-report-data", "data"),
        State("acknowledge-request", "data"),
        State("acknowledge-answered", "data"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Output("acknowledgements-seen", "data", allow_duplicate=True),
        Output("acknowledge-answered", "data"),
        Input("acknowledge-request", "data"),
        State("app-config", "data"),
        State("results-fingerprint", "data"),
        prevent_initial_call=True,
    )
    def acknowledge_alert(request, tab_config, fingerprint):
        """Record that the operator has seen an alert, and say what was
        recorded. The tab's own panel follows through
        ``acknowledgements-seen``; the click needs no event stream."""
        if not request:
            raise PreventUpdate
        clicks = [click if isinstance(click, dict) else {} for click in
                  (request if isinstance(request, list) else [None])]
        answered = clicks[-1].get("at")
        refused = remote_refusal()
        if refused:
            return notification(*refused), no_update, answered
        try:
            decisions = _decide(backend_manager, tab_config, fingerprint,
                                clicks)
        except Exception as exc:  # noqa: BLE001 - stated, with the type only
            logger.warning("An alert acknowledgement was not recorded",
                           exc_info=True)
            decisions = [(None, va.not_recorded(exc))]
        recorded = [click for click, (_name, outcome)
                    in zip(clicks, decisions) if outcome.ok]
        return (_toast(decisions),
                _stamp(recorded[-1]["results_dir"]) if recorded else no_update,
                answered)

    @app.callback(
        Output("acknowledgements-seen", "data"),
        Input("acknowledgements-announced", "data"),
        Input("update-interval", "n_intervals"),
        State("acknowledgements-seen", "data"),
        State("results-dir-path", "data"),
        prevent_initial_call=True,
    )
    def follow_acknowledgements(_announced, _n, seen, shown_dir):
        """Follow an acknowledgement this tab has not rendered, whichever
        interface made it."""
        stamp = _stamp(shown_dir)
        if stamp == seen:
            raise PreventUpdate
        return stamp

    @app.callback(
        Output("pathogen-modal-acknowledgement", "children"),
        Output("pathogen-modal-acknowledge-label", "children"),
        Output(DIALOG_BUTTON, "style"),
        Input("pathogen-report-data", "data"),
        Input("acknowledgements-seen", "data"),
    )
    def render_dialog_acknowledgement(report_data, _seen):
        """The acknowledgement of the alert the dialog is about."""
        return dialog_state(report_data)


def _stamp(results_dir: Any) -> Optional[List[int]]:
    """The log's stamp as the Store holds it after JSON (a list)."""
    stamp = log_stamp(results_dir) if isinstance(results_dir, str) else None
    return None if stamp is None else list(stamp)
