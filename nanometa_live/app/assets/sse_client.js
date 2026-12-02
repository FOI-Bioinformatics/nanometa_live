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
 * config.changed writes the tab's "config-version" Store instead: the mark
 * {announced: <time>} replaces the version the tab's configuration copy
 * holds, so the Dash callback that follows the configuration service reads
 * the service at once (follow_config_service). It bumps no sse-tick.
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
                 'resync', 'heartbeat', 'job.progress', 'job.done'];
    // Event types that cause a refresh. A heartbeat only keeps the stream
    // alive. readiness.changed is forwarded on the channel for other clients
    // of the stream and causes no refresh here: the Dash readiness Stores
    // follow the readiness service through their own polling callbacks.
    // config.changed is forwarded and causes no refresh either: a write to
    // sse-tick would walk the results tree on every watchlist toggle. It
    // marks the tab's config-version Store (FOLLOW below), which makes the
    // tab read the configuration service.
    // job.progress and job.done are forwarded for the React pages that
    // follow a job and cause no refresh: no Dash callback reads a job, and a
    // job that starts or stops the run reaches Dash as run.status.
    var REFRESH = {
        'hello': true, 'run.status': true, 'results.changed': true,
        'samples.changed': true, 'verdict.changed': true, 'resync': true
    };
    // Event types that make the tab follow the configuration service.
    var FOLLOW = {'config.changed': true};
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
            writeStore('config-version', {announced: Date.now()}, 1);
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
