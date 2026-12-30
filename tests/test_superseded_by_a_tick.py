"""An interval tick that superseded a change in flight still renders it.

dash-renderer drops a request in flight when the same callback is requested
again, and the newer request names only what fired it. A tick that comes while
a watchlist change or a new sample is being answered is then the only request
whose answer counts, and it names the interval alone. Such a tick is known
from the values: they are not the ones this tab last drew
(``debounce.render_mark``, ``debounce.other_inputs``). In a browser:
``tests/e2e/test_dash_superseded_request.py``.
"""

from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils import debounce
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_debounce_keeps_tab_news import NON_INTERVAL_INPUTS

pytestmark = pytest.mark.callback

FP = {"fp": "quiet", "ts": 1.0}
TICK = "update-interval.n_intervals"


def _ctx(fired, ticks=1, **inputs):
    """The context of a callback fired by ``fired``; ``inputs`` are the values
    of its Inputs, an underscore standing for the hyphen of an id."""
    values = {f"{name.replace('_', '-')}.data": value
              for name, value in inputs.items()}
    prop = TICK if fired == "tick" else f"{fired}.data"
    return MagicMock(
        triggered_id=prop.split(".")[0],
        triggered_prop_ids={prop: prop.split(".")[0]},
        inputs={"results-fingerprint.data": FP, TICK: ticks, **values})


def _runs(call):
    try:
        return call()
    except PreventUpdate:
        return None


@pytest.mark.parametrize(
    "other", [i for i in NON_INTERVAL_INPUTS if i != "results-fingerprint"])
def test_a_tick_with_a_value_not_drawn_is_not_redundant(other):
    name = other.replace("-", "_")
    drawn = debounce.render_mark(_ctx(other, **{name: "old"}), FP)
    assert debounce.interval_tick_is_redundant_store(
        _ctx("tick", ticks=2, **{name: "old"}), drawn, FP)
    assert not debounce.interval_tick_is_redundant_store(
        _ctx("tick", ticks=2, **{name: "new"}), drawn, FP)


def test_the_mark_follows_no_tick_and_no_new_time_of_the_same_results():
    one = debounce.render_mark(_ctx("tick", ticks=1, sample="a"), FP)
    later = _ctx("tick", ticks=9, sample="a")
    later.inputs["results-fingerprint.data"] = {**FP, "ts": 99.0}
    assert debounce.render_mark(later, {**FP, "ts": 99.0}) == one
    # A callback without other Inputs keeps the plain fingerprint.
    assert debounce.render_mark(_ctx("tick"), FP) == "quiet"


def _gates():
    from nanometa_live.app.tabs import main_tab, qc_tab
    main = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                           "main-results-due")
    qc = get_callback_fn(make_callback_app(qc_tab.register_qc_callbacks),
                         "qc-stats-due")

    def organisms(ctx, due, shown):
        with patch.object(main_tab, "ctx", ctx):
            return _runs(lambda: main(FP, None, "barcode01", [], 2, shown, due))

    def statistics(ctx, due, shown):
        with patch.object(qc_tab, "ctx", ctx):
            return _runs(lambda: qc(FP, "barcode01", 2, shown, due, {}))
    return {"organisms": (organisms, "main_watchlist_store"),
            "statistics": (statistics, "selected_sample")}


@pytest.mark.parametrize("which", ["organisms", "statistics"])
def test_a_gates_lost_answer_is_asked_for_by_the_tick(which):
    """The failure of ``test_the_star_of_dash_asks_the_same`` on CI: the
    gate's answer to the change was discarded, so the due Store is the one of
    the build before, and the worker was never started."""
    gate, name = _gates()[which]
    fired = name.replace("_", "-")
    built = gate(_ctx("results-fingerprint", **{name: "old"}), None, None)
    assert gate(_ctx("tick", **{name: "old"}), built, "quiet") is None

    lost = gate(_ctx(fired, **{name: "new"}), built, "quiet")
    assert lost["n"] == built["n"] + 1
    asked = gate(_ctx("tick", **{name: "new"}), built, "quiet")
    assert asked == lost, "the tick that superseded the change dropped it"

    # Once the answer has arrived the worker is started, and a tick during its
    # work does not start (and so replace) it again.
    assert gate(_ctx("tick", **{name: "new"}), asked, "quiet") is None


def test_the_verdict_banner_draws_a_watchlist_change_a_tick_superseded():
    from nanometa_live.app.tabs import dashboard_tab as dt
    fn = get_callback_fn(make_callback_app(dt.register_dashboard_callbacks),
                         "dashboard-verdict-banner",
                         input_contains="results-fingerprint")
    done = {"running": False, "completed": True}

    def banner(ctx, watchlist_state, shown):
        with patch.object(dt, "ctx", ctx):
            return _runs(lambda: fn(FP, watchlist_state, 7, "x",
                                    {"analysis_name": "x"}, done, None, shown))

    first = banner(_ctx("watchlist-tab-state", watchlist_tab_state=1), 1, None)
    shown = first[-1]
    assert banner(_ctx("tick", watchlist_tab_state=1), 1, shown) is None
    assert banner(_ctx("tick", watchlist_tab_state=2), 2, shown) is not None, (
        "the banner kept the verdict of the previous watchlist")
