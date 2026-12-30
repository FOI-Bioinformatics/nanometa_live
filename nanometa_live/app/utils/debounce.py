"""
The idle-tick gate of the results-driven Dash callbacks.

A callback that takes ``update-interval`` as a backstop Input asks
:func:`interval_tick_is_redundant_store` whether an invocation is an interval
tick with nothing new for its tab. What the tab last rendered is kept in a
``dcc.Store`` of that tab, written in the same response that carries the
render (:func:`render_mark`).

A tick can also be all that is left of a change. dash-renderer drops a request
in flight when the same callback is requested again, and the newer request
does not name what had fired the older one: a tick that comes while a
watchlist change or a new sample is being answered reaches the server as a
tick alone. The mark therefore holds the values of the callback's other Inputs
beside the fingerprint, so such a tick renders the change. With the fingerprint
alone the change was lost until the results next changed (found 2026-12-30):
the watched cards kept an organism that was switched off, and the verdict
banner the verdict of the previous watchlist.

Until 2026-12-15 most callbacks kept the mark in a dict of this module, one value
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

import hashlib
import json

from dash.exceptions import MissingCallbackContextException

UPDATE_INTERVAL = "update-interval"
#: Inputs that ``other_inputs`` leaves out: the tick, which is no news, and
#: the fingerprint, whose content hash the mark holds by itself.
_NOT_OTHER = (f"{UPDATE_INTERVAL}.", "results-fingerprint.")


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


def other_inputs(ctx) -> object:
    """A digest of the values of the callback's Inputs other than the interval
    and the results fingerprint; None when it has no other."""
    try:
        inputs = getattr(ctx, "inputs", None)
    except MissingCallbackContextException:     # called outside a callback
        return None
    if not isinstance(inputs, dict):
        return None
    others = {prop: value for prop, value in inputs.items()
              if not prop.startswith(_NOT_OTHER)}
    if not others:
        return None
    text = json.dumps(others, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def render_mark(ctx, fingerprint) -> object:
    """What a render shows: the results fingerprint and, for a callback with
    other Inputs, a digest of their values. A callback writes it into its
    rendered Store on every render path."""
    fp, others = _fp_value(fingerprint), other_inputs(ctx)
    return fp if fp is None or others is None else f"{fp}|{others}"


def interval_tick_is_redundant_store(ctx, rendered_fp, fingerprint) -> bool:
    """True when the interval tick alone fired the callback and this tab last
    rendered the same fingerprint and the same values of the other Inputs, so
    the callback should ``raise PreventUpdate``.

    ``rendered_fp`` is the value of the callback's own Store, read as a
    ``State``; the callback writes :func:`render_mark` into it on every render
    path. A gate in front of a ``background=True`` worker uses
    :func:`gate_tick_is_redundant` instead.
    """
    return (
        fired_by_interval_only(ctx)
        and rendered_fp is not None
        and rendered_fp == render_mark(ctx, fingerprint)
    )


def gate_tick_is_redundant(ctx, rendered_fp, due, fingerprint) -> bool:
    """:func:`interval_tick_is_redundant_store` for the main-process gate of a
    background worker.

    The worker writes the fingerprint it rendered (:func:`fp_to_store`); it
    does not have the gate's Inputs. Their digest is in the gate's own due
    Store as ``asked`` (:func:`other_inputs`). A gate answer the browser
    discarded leaves ``asked`` at the older values, and the tick then asks
    again; an answer that arrived has started the worker, and a tick during
    its work does not start it once more.
    """
    return (
        fired_by_interval_only(ctx)
        and rendered_fp is not None
        and rendered_fp == _fp_value(fingerprint)
        and (due or {}).get("asked") == other_inputs(ctx)
    )


def fp_to_store(fingerprint) -> object:
    """The fingerprint a background worker writes into its rendered Store
    (:func:`gate_tick_is_redundant`), and that of a callback whose only Inputs
    are the fingerprint and the interval."""
    return _fp_value(fingerprint)
