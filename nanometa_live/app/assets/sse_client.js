/**
 * Event-stream client for Nanometa Live.
 *
 * One browser keeps one EventSource on /api/v1/events. HTTP/1.1 allows about
 * six connections per origin across all tabs, and an open stream holds one
 * for as long as its tab lives, so the tab holding a Web Lock opens the
 * stream and forwards each event type on a BroadcastChannel. Every tab,
 * the holder included, turns an event into at most one write to the
 * "sse-tick" Store per 250 ms. Two callbacks take that Store as an Input
 * and refresh within seconds instead of waiting for the polling interval.
 *
 * config.changed writes the tab's "config-announced" Store instead: the mark
 * {announced: <time>} brings the Dash callback that follows the
 * configuration service at once (follow_config_service). It leaves the
 * version the tab's copy holds alone and bumps no sse-tick.
 *
 * job.done writes the tab's "job-announced" Store: a job that ended (a /v2
 * preparation, genome download or import) may have changed the stage
 * records or the genome cache, and the Dash callback that follows a
 * preparation change made elsewhere (follow_preparation_elsewhere) asks at
 * once instead of at the next polling tick. It bumps no sse-tick.
 *
 * alerts.acknowledged writes the tab's "acknowledgements-announced" Store:
 * the Dash callback that follows an acknowledgement made elsewhere
 * (follow_acknowledgements) compares the log's stamp at once. It bumps no
 * sse-tick.
 *
 * The polling interval stays as the fallback. This script has no retry or
 * polling of its own: when the app runs on the legacy server there is no
 * stream, and the request is answered with the Dash index page (HTTP 200,
 * text/html). The browser aborts the EventSource for that content type,
 * logs one console error and does not reconnect; the interval drives the
 * page as before.
 *
 * Without Web Locks or BroadcastChannel no stream is opened at all. Web
 * Locks exist only in a secure context (https, or http on a loopback
 * address), so a page opened at http://<LAN address> lacks them; one stream
 * per tab there would let six tabs take every connection the browser allows
 * to the origin. Such a page follows the polling interval, as it did before
 * the stream existed.
 */
(function () {
    'use strict';

    var NAME = 'nanometa-sse';
    var URL_PATH = '/api/v1/events';
    var TYPES = ['hello', 'run.status', 'results.changed', 'config.changed',
                 'samples.changed', 'verdict.changed', 'readiness.changed',
                 'resync', 'heartbeat', 'job.progress', 'job.done',
                 'alerts.acknowledged'];
    // Event types that cause a refresh. A heartbeat only keeps the stream
    // alive. readiness.changed is forwarded on the channel for other clients
    // of the stream and causes no refresh here: the Dash readiness Stores
    // follow the readiness service through their own polling callbacks.
    // config.changed is forwarded and causes no refresh either: a write to
    // sse-tick would walk the results tree on every watchlist toggle. It
    // marks the tab's config-announced Store (FOLLOW below), which makes
    // the tab read the configuration service.
    // job.progress and job.done are forwarded for the React pages that
    // follow a job and cause no refresh: a job that starts or stops the run
    // reaches Dash as run.status. job.done marks the tab's job-announced
    // Store (ANNOUNCE below), which makes the preparation follow gate
    // compare two file stamps.
    // alerts.acknowledged is forwarded and causes no refresh: no result
    // changed, and a write to sse-tick would walk the results tree. It marks
    // the tab's acknowledgements-announced Store (ANNOUNCE below).
    var REFRESH = {
        'hello': true, 'run.status': true, 'results.changed': true,
        'samples.changed': true, 'verdict.changed': true, 'resync': true
    };
    // Event types that make the tab follow the configuration service.
    var FOLLOW = {'config.changed': true};
    // Event types that mark a Store of their own, whose callback asks whether
    // something this tab shows has changed: a preparation, an
    // acknowledgement.
    var ANNOUNCE = {'job.done': 'job-announced',
                    'alerts.acknowledged': 'acknowledgements-announced'};
    var DEBOUNCE_MS = 250;
    var SET_ATTEMPTS = 10;
    var SET_RETRY_MS = 500;

    var lastWrite = 0;
    var pending = null;

    function writeStore(id, data, attempt) {
        if (window.dash_clientside &&
                typeof window.dash_clientside.set_props === 'function') {
            try {
                window.dash_clientside.set_props(id, {data: data});
                return;
            } catch (err) {
                // The Store is not in the layout yet; fall through to retry.
            }
        }
        if (attempt < SET_ATTEMPTS) {
            setTimeout(function () { writeStore(id, data, attempt + 1); },
                       SET_RETRY_MS);
        }
    }

    function writeTick(attempt) {
        writeStore('sse-tick', Date.now(), attempt);
    }

    function schedule() {
        if (pending !== null) {
            return;
        }
        var wait = Math.max(0, lastWrite + DEBOUNCE_MS - Date.now());
        pending = setTimeout(function () {
            pending = null;
            lastWrite = Date.now();
            writeTick(1);
        }, wait);
    }

    function handle(type) {
        if (REFRESH[type]) {
            schedule();
        }
        if (FOLLOW[type]) {
            writeStore('config-announced', {announced: Date.now()}, 1);
        }
        if (ANNOUNCE[type]) {
            writeStore(ANNOUNCE[type], {announced: Date.now()}, 1);
        }
    }

    function openSource(forward) {
        var source = new EventSource(URL_PATH);
        TYPES.forEach(function (type) {
            source.addEventListener(type, function () { forward(type); });
        });
        return source;
    }

    if (!('locks' in navigator) || !('BroadcastChannel' in window)) {
        // No sharing available (not a secure context): no stream; the
        // polling interval drives this page.
        return;
    }

    var channel = new BroadcastChannel(NAME);
    channel.onmessage = function (e) { handle(e.data); };

    // The lock callback returns a promise that never resolves, so the lock
    // is held until the tab closes; the next waiting tab then opens the stream.
    navigator.locks.request(NAME, function () {
        openSource(function (type) {
            handle(type);              // a channel does not deliver to its sender
            channel.postMessage(type);
        });
        return new Promise(function () {});
    });
})();
