"""Acknowledging an alert in the Dash interface.

Three callbacks, all in the main process:

- ``acknowledge_alert`` answers the buttons of the alert cards and of the
  Pathogen Report dialog. It decides with the same functions as the API
  (``viewmodels/acknowledgements.py``): the session's configuration and
  status, the verdict and the panel of that verdict's hits, all read in the
  request. A page from another computer is refused (C14).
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
from typing import Any, Dict, List, Mapping, Optional, Tuple

from dash import ALL, Input, Output, State, ctx, no_update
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
    ActionHit, AlertPanel, EntryIdentity, gather_alert_panel)
from nanometa_live.viewmodels.verdict import gather_verdict

logger = logging.getLogger(__name__)

#: The dialog's button.
DIALOG_BUTTON = "pathogen-modal-acknowledge"
#: The title of an answer that left a line on disk, now or earlier.
ACKNOWLEDGED = "Alert acknowledged"
_HIDDEN = {"display": "none"}


# --------------------------------------------------------------------------- #
# What was clicked
# --------------------------------------------------------------------------- #

def _clicked() -> Any:
    """The id of the button that was clicked. None when none was: Dash fires
    the callback for every button a render adds, with no clicks."""
    for trigger in ctx.triggered:
        if trigger.get("value"):
            return ctx.triggered_prop_ids.get(trigger["prop_id"])
    return None


def _shown(button: Any, report_data: Any, shown_dir: Any
           ) -> Tuple[Optional[EntryIdentity], Any, Any]:
    """(entry, reads, results folder) as the clicked button's card or dialog
    showed them. The dialog keeps the folder its report was read from: it
    can stay open while the tab follows the session to another one."""
    if button == DIALOG_BUTTON:
        hit, folder = _dialog_hit(report_data)
        return ((None, None, shown_dir) if hit is None
                else (hit.identity, hit.reads, folder))
    return identity_from_text(button.get("entry")), button.get("reads"), shown_dir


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


def _transition_in_flight(backend_manager: Any) -> Optional[str]:
    """The start or stop in progress now; None when it cannot be read (the
    status is asked as well)."""
    try:
        return backend_manager.transition_kind_in_flight()
    except Exception:  # noqa: BLE001 - an unknown transition refuses nothing
        logger.debug("No transition for an acknowledgement", exc_info=True)
        return None


def _decide(backend_manager: Any, tab_config: Any, fingerprint: Any,
            identity: Optional[EntryIdentity], reads: Any,
            shown_dir: Any) -> va.AckOutcome:
    """The verdict of the session's results now, the panel of that verdict's
    hits, and the shared decision on them. One load of the aggregate
    report."""
    config, status = _session(tab_config)
    result = gather_verdict(
        config=config, status=status,
        dir_seen=_fingerprint_marks_dir_seen(fingerprint),
        validation_has_results=False, available_samples=None)
    panel = gather_alert_panel(result, config)
    refusal = va.starting_refusal(status,
                                  _transition_in_flight(backend_manager))
    if refusal is not None:
        return refusal
    return va.acknowledge(
        results_dir=resolve_outdir_for_fingerprint(config),
        shown_dir=shown_dir, identity=identity, reads=reads, panel=panel,
        made_in="dash", verdict_state=result.descriptor.state,
        total_reads=result.total_reads)


def _toast(outcome: va.AckOutcome) -> Dict[str, Any]:
    if outcome.ok:
        return notification(ACKNOWLEDGED, outcome.sentence, "info")
    level = "danger" if outcome.code == "not_recorded" else "warning"
    return notification(va.NOT_RECORDED, outcome.sentence, level)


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

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Output("acknowledgements-seen", "data", allow_duplicate=True),
        Input({"type": ACK_BUTTON, "entry": ALL, "reads": ALL}, "n_clicks"),
        Input(DIALOG_BUTTON, "n_clicks"),
        State("results-dir-path", "data"),
        State("pathogen-report-data", "data"),
        State("app-config", "data"),
        State("results-fingerprint", "data"),
        prevent_initial_call=True,
    )
    def acknowledge_alert(_cards, _dialog, shown_dir, report_data, tab_config,
                          fingerprint):
        """Record that the operator has seen an alert, and say what was
        recorded. The tab's own panel follows through
        ``acknowledgements-seen``; the click needs no event stream."""
        button = _clicked()
        if button is None:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return notification(*refused), no_update
        try:
            identity, reads, folder = _shown(button, report_data, shown_dir)
            outcome = _decide(backend_manager, tab_config, fingerprint,
                              identity, reads, folder)
        except Exception as exc:  # noqa: BLE001 - stated, with the type only
            logger.warning("An alert acknowledgement was not recorded",
                           exc_info=True)
            outcome = va.not_recorded(exc)
        return (_toast(outcome),
                _stamp(folder) if outcome.ok else no_update)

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
