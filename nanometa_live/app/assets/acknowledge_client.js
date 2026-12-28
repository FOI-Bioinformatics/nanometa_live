/*
 * The click on an Acknowledge button of the Dash page.
 *
 * The buttons are no Input of a server callback: every render of the alert
 * panel adds buttons, which requests such a callback again, and dash-renderer
 * then discards the answer of the click in flight, a "Not recorded" included.
 * This function takes the buttons and writes the click to the Store
 * "acknowledge-request", the only Input of the server callback
 * (acknowledge_alert, dashboard_acknowledge.py).
 *
 * A request lists every click that has no answer yet. A second click made
 * while the first is being decided replaces that callback and its answer, so
 * it carries the first one along and the new answer states both; recording
 * an alert twice leaves one line.
 */
(function () {
    'use strict';

    var DIALOG_BUTTON = 'pathogen-modal-acknowledge';
    // A click whose answer never came (a server that went away) is not sent
    // again after this time: it would be recorded with a later time.
    var UNANSWERED_MS = 60000;

    // What the clicked control showed: the entry, its reads, and the results
    // folder the control was drawn from, not the one the tab is on now.
    function clickOf(propId, panelDir, report) {
        var id = propId.slice(0, propId.lastIndexOf('.'));
        if (id === DIALOG_BUTTON) {
            var alert = (report && report.alert) || {};
            return {entry: alert.entry, reads: alert.reads,
                    results_dir: alert.results_dir};
        }
        var button = JSON.parse(id);
        return {entry: button.entry, reads: button.reads,
                results_dir: panelDir};
    }

    function same(a, b) {
        return a.entry === b.entry && a.reads === b.reads &&
            a.results_dir === b.results_dir;
    }

    function request(_cards, _dialog, panelDir, report, sent, answered) {
        var dash = window.dash_clientside;
        // Dash fires this for every button a render adds, with no clicks.
        var fired = dash.callback_context.triggered.filter(function (t) {
            return t.value;
        });
        if (!fired.length) { return dash.no_update; }
        var now = Date.now();
        var list = (sent || []).filter(function (click) {
            return click.at > (answered || 0) &&
                now - click.at < UNANSWERED_MS;
        });
        var at = Math.max(now, (answered || 0) + 1,
                          list.length ? list[list.length - 1].at + 1 : 0);
        fired.forEach(function (trigger, i) {
            var click = clickOf(trigger.prop_id, panelDir, report);
            list = list.filter(function (held) { return !same(held, click); });
            click.at = at + i;
            list.push(click);
        });
        return list;
    }

    window.dash_clientside = window.dash_clientside || {};
    window.dash_clientside.acknowledge = {request: request};
})();
