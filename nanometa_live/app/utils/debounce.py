"""
The idle-tick gate of the results-driven Dash callbacks.

A callback that takes ``update-interval`` as a backstop Input asks
:func:`interval_tick_is_redundant_store` whether an invocation is an interval
tick with nothing new for its tab. What the tab last rendered is kept in a
``dcc.Store`` of that tab, written in the same response that carries the
render (:func:`fp_to_store`).

Until 2026-12-15 most callbacks kept it in a dict of this module, one value
per callback for the whole process, stamped before the browser had the
answer. When dash-renderer discarded that answer (a newer request of the same
callback superseded it), every later interval tick was judged redundant and
the tab stayed stale until the results changed or the memo's 120 s expiry
passed (the Validation tab in the 2026-08-19 field report; on CI the alert
panel, the verdict banner and the Reports tab of PR #104). A Store written
with the render cannot record a render the browser never applied. The same
module held a process-wide time debounce, which could drop the tick that
replaces a lost answer; no callback uses one.
"""

UPDATE_INTERVAL = "update-interval"


def _fp_value(fingerprint) -> object:
    """Extract the content hash from a results-fingerprint store value."""
    if isinstance(fingerprint, dict):
        return fingerprint.get("fp")
    return fingerprint


def fired_by_interval_only(ctx) -> bool:
    """True when the ``update-interval`` tick, and nothing else, fired the callback.

    Any other trigger (the tab's results-fingerprint or run-state Store, a
    Store the tab wrote, a click, the initial call, any other component
    whose id happens to contain "interval") carries news for this tab.
    Deciding from ``ctx.triggered_id`` alone let only the fingerprint
    through: it names one trigger, and when an interval tick and another
    Input fire a callback together it can name the interval (review of
    2026-11-27, final review of 2026-11-28).
    """
    prop_ids = getattr(ctx, "triggered_prop_ids", None)
    if isinstance(prop_ids, dict):
        return bool(prop_ids) and all(
            cid == UPDATE_INTERVAL for cid in prop_ids.values())
    return getattr(ctx, "triggered_id", None) == UPDATE_INTERVAL


def triggered_by(ctx, component_id: str) -> bool:
    """True when ``component_id`` is among the inputs that fired the callback.

    ``ctx.triggered_id`` names one trigger. When an interval tick and a Store
    written further down the same chain fire a callback together, that one
    may be the interval, and a gate keyed on it alone would call the
    invocation a redundant tick. This looks at all of them.
    """
    prop_ids = getattr(ctx, "triggered_prop_ids", None)
    if isinstance(prop_ids, dict):
        return component_id in prop_ids.values()
    return getattr(ctx, "triggered_id", None) == component_id


def interval_tick_is_redundant_store(ctx, rendered_fp, fingerprint) -> bool:
    """True when the interval tick alone fired the callback and the data
    fingerprint equals the one this tab last rendered, so the callback should
    ``raise PreventUpdate``.

    ``rendered_fp`` is the value of the callback's own Store, read as a
    ``State``; the callback writes :func:`fp_to_store` of the fingerprint
    into it on every render path. Because the Store travels with the
    browser, the gate also works for ``background=True`` callbacks, whose
    DiskcacheManager worker starts in a new process for each invocation.
    """
    return (
        fired_by_interval_only(ctx)
        and rendered_fp is not None
        and rendered_fp == _fp_value(fingerprint)
    )


def fp_to_store(fingerprint) -> object:
    """The value to write into a callback's rendered-fingerprint Store.

    Companion to :func:`interval_tick_is_redundant_store`; extracts the same
    content hash the predicate compares, so the two cannot drift.
    """
    return _fp_value(fingerprint)
