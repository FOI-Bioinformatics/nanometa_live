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

The signature buckets the freshness map's epoch timestamps as if they were
ages, so its freshness column reads "stale" for every sample with data and
a change of freshness band alone never rebuilds the options (the label lags
until another change). That defect is kept on purpose for now: see the
strict xfail and the test that pins the rebuild rate below.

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


def test_ages_advancing_across_a_band_boundary_rewrite_nothing(selector):
    """Only time passes: the callback raises PreventUpdate on every tick.

    The freshness map is non-empty and its ages advance tick by tick across
    the 60 s band boundary; nothing else changes. A signature that followed
    the bands rebuilt the options whenever any barcode crossed a band, which
    a review simulation put at about every tick at 24 and 96 barcodes, the
    2026-08-19 "rewritten on every poll" condition.
    """
    from nanometa_live.app.callbacks import samples as s

    last_data = 1_000_000.0
    freshness = {"barcode01": last_data, "barcode02": last_data - 30}
    clock = MagicMock()
    with patch.object(s, "time", clock):
        clock.time.return_value = last_data + 50
        first = _select(selector, SAMPLES, freshness)
        assert first is not None
        stored = _signature(first)
        for age in (55, 59, 61, 65, 90, 120):
            clock.time.return_value = last_data + age
            result = _select(selector, SAMPLES, freshness, rendered=stored)
            assert result is None, (
                f"the options were rebuilt at age {age} s with nothing but "
                "time changing")


@pytest.mark.xfail(strict=True, reason=(
    "Known defect, kept on purpose: the selector signature buckets the "
    "freshness map's epoch timestamps as if they were ages, so a change of "
    "freshness band alone never rebuilds the options and the label lags "
    "until another change. Not fixed in the latency branch because a "
    "signature that follows the bands rebuilds the options on about every "
    "tick (review simulation of 2026-11-28 with the real _freshness_bucket: "
    "100% of ticks at 24 barcodes with a file every 90-180 s, 85% at 400 s, "
    "about 100% at 96 barcodes), the 2026-08-19 starvation condition. Needs "
    "a browser measurement at 24 and 96 barcodes first."))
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
