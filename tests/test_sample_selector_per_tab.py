"""The sample selector compares with what THIS tab last rendered.

``update_sample_selector_options`` skips a rebuild when the options would
not differ, because a dropdown rewritten on every poll stays pending and
Dash defers every callback keyed on it (2026-08-19;
``tests/test_sample_selector_churn.py`` pins the signature). The "last
rendered" signature was a closure value, one for the whole process: after
one tab rendered a new signature, every other tab's invocation for the same
change was skipped, and those tabs kept their old options, dataless marks
and batch badges until the signature changed again (for the last change of
a run, for good; re-review of follow-up C, 2026-11-28). It is now the tab's
own ``sample-selector-signature`` Store.

The signature also bucketed the freshness map's timestamps as if they were
ages, so every sample with data read "stale" in it whatever its age, and a
bucket change ("now" to "recent") never rebuilt the options.

``_select`` passes the tab's stored signature only when the callback
accepts one, so each test fails by its own assertion on the commit before
the Store existed.
"""

import inspect
import time
from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.callback

SAMPLES = ["All Samples", "barcode01", "barcode02"]
MAPPING = {"barcode01": {"kraken2": ["x"]}, "barcode02": {"kraken2": ["y"]}}


@pytest.fixture
def selector():
    from nanometa_live.app.callbacks import samples as s

    app = make_callback_app(lambda a: s.register_samples(a, MagicMock()))
    fn = get_callback_fn(app, "sample-selector", input_contains="available-samples")
    with patch.object(s, "batch_progress", return_value=None):
        yield fn


def _select(fn, samples, freshness, value="All Samples", rendered=None):
    """One tab's invocation; None when it raised PreventUpdate."""
    args = [samples, freshness, value, MAPPING, {}]
    if "rendered_signature" in inspect.signature(fn).parameters:
        args.append(rendered)
    try:
        return fn(*args)
    except PreventUpdate:
        return None


def _text(options):
    import json
    from plotly.utils import PlotlyJSONEncoder
    return json.dumps(options, cls=PlotlyJSONEncoder)


def _signature(result):
    return result[2] if result is not None and len(result) > 2 else None


def test_the_same_change_updates_the_selector_in_two_tabs(selector):
    old = _select(selector, SAMPLES[:2], {})
    assert old is not None
    # Both tabs showed the old list; tab A gets the new one first.
    tab_a = _select(selector, SAMPLES, {}, rendered=_signature(old))
    assert tab_a is not None
    tab_b = _select(selector, SAMPLES, {}, rendered=_signature(old))
    assert tab_b is not None, "the second tab's selector kept its old options"
    assert "barcode02" in _text(tab_b[0])


def test_nothing_new_for_this_tab_rewrites_nothing(selector):
    first = _select(selector, SAMPLES, {})
    assert first is not None
    again = _select(selector, SAMPLES, {}, rendered=_signature(first))
    assert again is None, (
        "a selector rewritten with unchanged options stays pending and "
        "starves every callback keyed on it")


def test_a_freshness_band_change_rebuilds_the_options(selector):
    now = time.time()
    fresh = _select(selector, SAMPLES, {"barcode01": now - 10})
    assert fresh is not None
    assert '"now"' in _text(fresh[0])
    later = _select(selector, SAMPLES, {"barcode01": now - 120},
                    rendered=_signature(fresh))
    assert later is not None, (
        "barcode01 went from 'now' to 'recent' and the selector kept 'now'")
    assert '"recent"' in _text(later[0])


def test_the_selected_value_is_kept_or_reset_as_before(selector):
    kept = _select(selector, SAMPLES, {}, value="barcode02")
    assert kept is not None and kept[1] is not None
    from dash import no_update
    assert kept[1] is no_update
    gone = _select(selector, SAMPLES[:2], {}, value="barcode02",
                   rendered=_signature(kept))
    assert gone is not None and gone[1] == "All Samples"
