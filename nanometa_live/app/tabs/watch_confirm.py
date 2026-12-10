"""Dash's question before a star switches off an organism with a present
alert (plan 4g, ruling R32).

A star of the Organisms tab that gets the question (``CONFIRM_ALERT``) in
place of a change writes it to the Store ``watch-confirm-question``, which
opens the dialog. "Switch off" sends the entry named there again, confirmed;
"Keep watching" closes it. The dialog is in ``components/watch_confirm.py``;
whether to ask, and the words of the question, are
``viewmodels/organism_watch.switch_entry_off``'s, for both interfaces.
"""

from typing import Any, Callable, Dict, Optional
from uuid import uuid4

from dash import Dash, Input, Output, State, ctx, no_update

from nanometa_live.app.tabs.dashboard_acknowledge import alerts_now
from nanometa_live.app.utils.config_follow import remote_refusal, toast_message
from nanometa_live.app.utils.watchlist_follow import tab_state
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.service_outcomes import (
    CONFIRM_ALERT, CONFIRM_ALERT_TITLE, NO_SERVICE_SENTENCE,
    NOT_CHANGED_TITLE, WatchlistOutcome)
from nanometa_live.viewmodels.organism_watch import (
    CHANGED_TITLE, switch_entry_off)


def question_of(outcome: WatchlistOutcome) -> Optional[Dict[str, Any]]:
    """The question's Store value, or None when ``outcome`` asks nothing.
    ``id`` makes each question a new value, so that one asked again opens the
    dialog again."""
    if outcome.code != CONFIRM_ALERT:
        return None
    return {"title": CONFIRM_ALERT_TITLE, "question": outcome.sentence,
            "entry_id": outcome.entry_id, "id": uuid4().hex}


def register_watch_confirm(app: Dash, store_data: Callable[[Any], Any]) -> None:
    """The dialog's callbacks. ``store_data(manager)`` is the value of
    ``main-watchlist-store``, which the stars write too."""

    @app.callback(
        Output("watch-confirm-modal", "is_open"),
        Output("watch-confirm-title", "children"),
        Output("watch-confirm-text", "children"),
        Input("watch-confirm-question", "data"),
        prevent_initial_call=True,
    )
    def show_watch_question(question):
        if not question:
            return False, no_update, no_update
        return True, question.get("title"), question.get("question")

    @app.callback(
        Output("main-watchlist-store", "data", allow_duplicate=True),
        Output("toast-message", "data", allow_duplicate=True),
        Output("watchlist-tab-state", "data", allow_duplicate=True),
        Output("watch-confirm-question", "data", allow_duplicate=True),
        Input("watch-confirm-off", "n_clicks"),
        Input("watch-confirm-keep", "n_clicks"),
        State("watch-confirm-question", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def answer_watch_question(_off, _keep, question, config):
        """Switch the entry of the question off, or leave it as it is."""
        entry_id = (question or {}).get("entry_id")
        if ctx.triggered_id != "watch-confirm-off" or not entry_id:
            return no_update, no_update, no_update, None
        refused = remote_refusal()
        if refused:
            return no_update, toast_message(*refused), no_update, None
        service = get_watchlist_service()
        if service is None:
            return (no_update, toast_message(
                NOT_CHANGED_TITLE, NO_SERVICE_SENTENCE, "warning"),
                no_update, None)
        outcome = switch_entry_off(service, entry_id, alerts_now(config),
                                   confirmed=True)
        if not outcome.ok:
            return (no_update, toast_message(
                NOT_CHANGED_TITLE, outcome.sentence, "warning"),
                no_update, None)
        return (store_data(service.manager),
                toast_message(CHANGED_TITLE if outcome.changed
                              else NOT_CHANGED_TITLE, outcome.sentence, "info"),
                tab_state(f"star-confirmed-{entry_id}"), None)
