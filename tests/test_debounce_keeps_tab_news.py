"""A process-wide debounce or render memo must not discard news for a tab.

The Dash process serves every open tab, and the debounce timer and the
render memo in ``app/utils/debounce.py`` are one value per callback for the
whole process. An invocation that carries news for its tab (its own
``results-fingerprint`` or ``run-state`` Store, or another Store the tab
wrote, among the triggers) has not been rendered in that tab, whatever the
timer or memo says about another invocation. Only an invocation fired by the
interval tick alone may be discarded by them, which is what they were
written for: an interval tick that finds nothing new stays cheap.

Found when the hub's active tick floor went from 2 s to 1 s (2026-11-28):
one freshly written report makes the hub publish ``results.changed`` twice,
1.01 s apart (once with the fingerprint's settling marker, once when the
report has settled), and the 2 s debounce on the alert panel and the
quality card then dropped the second, settled refresh every time. The two
tab case (the second tab's refresh for the same change arrives within
milliseconds) dropped it at any floor.

The debounce's clock is controlled through ``debounce.time.time``; no test
sleeps.
"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils import debounce
from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.callback

KRAKEN_DF = pd.DataFrame({
    "%": [80.0], "cumul_reads": [800], "reads": [800],
    "rank": ["S"], "taxid": [666], "name": ["Testus organismus"],
})
CONFIG = {"visualization_only": True, "results_output_directory": "/x"}

FINGERPRINT = "results-fingerprint"
INTERVAL = "update-interval"
WATCHLIST = "watchlist-tab-state"


def _ctx(*fired):
    """A callback context fired by ``fired`` (the first is ``triggered_id``)."""
    props = {f"{cid}.{'n_intervals' if cid == INTERVAL else 'data'}": cid
             for cid in fired}
    return MagicMock(triggered_id=fired[0] if fired else None,
                     triggered_prop_ids=props,
                     triggered=[{"prop_id": p} for p in props] or
                     [{"prop_id": "."}])


@pytest.fixture(autouse=True)
def clean_memos():
    debounce._debounce_timestamps.clear()
    debounce._render_fp.clear()
    yield
    debounce._debounce_timestamps.clear()
    debounce._render_fp.clear()


@pytest.fixture
def clock():
    """The debounce module's wall clock, set by the test."""
    now = {"t": 1_000_000.0}
    with patch.object(debounce.time, "time", lambda: now["t"]):
        yield now


@pytest.fixture
def dashboard_app():
    from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
    return make_callback_app(register_dashboard_callbacks)


def _panel(app, ctx, fp, watchlist_state=None, shown=None):
    """``shown``: the fingerprint the tab's rendered Store holds."""
    from nanometa_live.app.tabs import dashboard_tab as dt

    fn = get_callback_fn(app, "dashboard-pathogen-alert-container",
                         input_contains=FINGERPRINT)
    with patch.object(dt, "load_kraken_data", return_value=KRAKEN_DF), \
         patch.object(dt, "_check_pathogens_both", return_value=([], [])), \
         patch.object(dt, "build_alert_panel", return_value=None), \
         patch.object(dt, "render_alert_panel",
                      return_value=("rendered", {"display": "block"})), \
         patch.object(dt, "os") as mock_os, \
         patch.object(dt, "ctx", ctx):
        mock_os.path.isdir.return_value = True
        return fn({"fp": fp}, watchlist_state, 1, None, CONFIG, {},
                  ["barcode01"], shown)


def _quality(app, ctx, fp):
    from nanometa_live.app.tabs import dashboard_tab as dt
    from nanometa_live.viewmodels import dashboard as dv

    fn = get_callback_fn(app, "dashboard-quality-card-content")
    with patch.object(dv, "load_nanoplot_stats",
                      return_value={"mean_read_quality": 18.0}), \
         patch.object(dv, "os") as mock_os, \
         patch.object(dt, "ctx", ctx):
        mock_os.path.isdir.return_value = True
        return fn({"fp": fp}, CONFIG, {})


def _rendered(call):
    try:
        return call() is not None
    except PreventUpdate:
        return False


# --------------------------------------------------------------------------- #
# One tab: a settling refresh and the settled one 1 s later
# --------------------------------------------------------------------------- #

class TestTwoChangesOneSecondApart:
    def test_both_reach_the_alert_panel(self, dashboard_app, clock):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1"))
        clock["t"] += 1.0
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second results change, 1 s after the first, was discarded")

    def test_both_reach_the_quality_card(self, dashboard_app, clock):
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "1"))
        clock["t"] += 1.0
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second results change, 1 s after the first, was discarded")

    def test_a_change_that_arrives_with_the_interval_tick_reaches_the_panel(
            self, dashboard_app, clock):
        # The interval tick caused the fingerprint change and is listed first.
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1"))
        clock["t"] += 1.0
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL, FINGERPRINT), "2"))

    def test_a_second_watchlist_toggle_reaches_the_panel(self, dashboard_app,
                                                         clock):
        # A toggle changes the tab's watchlist-tab-state, not the fingerprint;
        # a dropped toggle left the panel on the previous watchlist until the
        # render memo expired (120 s), because every later interval tick
        # carried the fingerprint the memo already held.
        assert _rendered(lambda: _panel(dashboard_app, _ctx(WATCHLIST), "1", 1))
        clock["t"] += 0.5
        assert _rendered(lambda: _panel(dashboard_app, _ctx(WATCHLIST), "1", 2))


# --------------------------------------------------------------------------- #
# Two tabs: the same change reaches both within milliseconds
# --------------------------------------------------------------------------- #

class TestTheSameChangeInTwoTabs:
    def test_the_alert_panel_renders_in_both(self, dashboard_app, clock):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        clock["t"] += 0.005
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second tab's refresh for the same change was discarded")

    def test_the_quality_card_renders_in_both(self, dashboard_app, clock):
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2"))
        clock["t"] += 0.005
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2"))

    def test_the_sample_list_renders_in_both(self, clock):
        import dash
        from nanometa_live.app.callbacks.samples import register_samples

        app = make_callback_app(lambda a: register_samples(a, MagicMock()))
        fn = get_callback_fn(app, "available-samples")
        with patch.object(dash, "ctx", _ctx(FINGERPRINT)):
            assert fn({"fp": "2"}, 1, {}, [], {}) == (["All Samples"], {})
        # The second tab's change came with its interval tick, listed first.
        with patch.object(dash, "ctx", _ctx(INTERVAL, FINGERPRINT)):
            try:
                result = fn({"fp": "2"}, 2, {}, [], {})
            except PreventUpdate:
                result = None
        assert result == (["All Samples"], {}), (
            "the second tab's sample list kept its previous value because "
            "the first tab had rendered this fingerprint")


# --------------------------------------------------------------------------- #
# What the debounce and the memo are for is kept
# --------------------------------------------------------------------------- #

class TestAnIntervalTickWithNothingNewIsStillSkipped:
    def test_the_alert_panel_skips_a_redundant_interval_tick(self, dashboard_app,
                                                             clock):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        clock["t"] += 10.0
        from nanometa_live.app.tabs import dashboard_tab as dt
        with patch.object(dt, "load_kraken_data") as load:
            assert not _rendered(lambda: _panel(
                dashboard_app, _ctx(INTERVAL), "2", shown="2"))
        load.assert_not_called()

    def test_an_interval_tick_after_a_lost_render_renders(self, dashboard_app,
                                                          clock):
        """The panel rendered fingerprint "2", and dash-renderer discarded
        that answer (a newer request of the same callback was sent before it
        came back), so the tab's Store still holds what it held before. The
        next interval tick, at once or later, renders: it does not ask what
        the process last built. With the process-wide memo and its 2 s
        debounce, a freshly opened tab kept no cards for 60 s on CI (PR
        #104, 2026-12-14)."""
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        clock["t"] += 0.5
        assert _rendered(lambda: _panel(dashboard_app, _ctx(INTERVAL), "2"))
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL), "2", shown="1"))

    def test_the_reports_tab_renders_after_a_lost_render(self, clock):
        """As for the panel: a lost Reports render left the MultiQC browser
        test's tab on its previous content through three results changes
        on CI (PR #104, 2026-12-15)."""
        from nanometa_live.app.tabs import reports_tab

        app = make_callback_app(reports_tab.register_reports_callbacks)
        fn = get_callback_fn(app, "reports-content.children")

        def render(ctx, shown):
            with patch.object(reports_tab, "ctx", ctx), \
                    patch.object(reports_tab, "gather_reports"), \
                    patch.object(reports_tab, "render_reports",
                                 return_value="rendered"):
                return fn("reports-tab", {"fp": "2"}, 1, CONFIG, shown)

        assert _rendered(lambda: render(_ctx(FINGERPRINT), None))
        assert _rendered(lambda: render(_ctx(INTERVAL), "1"))
        assert not _rendered(lambda: render(_ctx(INTERVAL), "2"))

    def test_the_banner_renders_after_a_lost_render(self, dashboard_app, clock):
        """As for the panel: a reloaded tab whose first banner answer was
        discarded kept the layout's STANDBY text for up to 120 s."""
        from nanometa_live.app.tabs import dashboard_tab as dt

        fn = get_callback_fn(dashboard_app, "dashboard-verdict-banner",
                             input_contains=FINGERPRINT)
        done = {"running": False, "completed": True}

        def banner(ctx, shown):
            with patch.object(dt, "ctx", ctx):
                return fn({"fp": "quiet"}, None, 7, "x",
                          {"analysis_name": "x"}, done, None, shown)

        assert _rendered(lambda: banner(_ctx(FINGERPRINT), None))
        assert _rendered(lambda: banner(_ctx(INTERVAL), None))
        assert not _rendered(lambda: banner(_ctx(INTERVAL), "quiet"))

    def test_the_qc_tab_skips_a_redundant_interval_tick(self, tmp_path, clock):
        """QC-82: on the Quality Control tab an interval tick that finds the
        fingerprint already rendered builds no view (the strip, the table
        and the charts) and the worker's gate hands nothing on."""
        from nanometa_live.app.tabs import qc_tab

        app = make_callback_app(qc_tab.register_qc_callbacks)
        config = {"results_output_directory": str(tmp_path)}
        strip = get_callback_fn(app, "qc-stage-strip")
        table = get_callback_fn(app, "per-sample-table")
        plots = get_callback_fn(app, "cumul-reads-graph")
        gate = get_callback_fn(app, "qc-stats-due")
        calls = [
            (strip, ({"fp": "2"}, "All Samples", 1, config, {})),
            (table, ({"fp": "2"}, "All Samples", 1, "qc-tab", config, {})),
            (plots, ({"fp": "2"}, "All Samples", 1, "qc-tab", config, {})),
        ]
        with patch.object(qc_tab, "ctx", _ctx(FINGERPRINT)):
            for fn, args in calls:
                fn(*args)
        with patch.object(qc_tab, "ctx", _ctx(INTERVAL)), \
             patch.object(qc_tab, "gather_qc") as view, \
             patch.object(qc_tab, "gather_qc_table") as rows, \
             patch.object(qc_tab, "gather_qc_charts") as charts, \
             patch.object(qc_tab, "load_chopper_counts") as counts:
            for fn, args in calls:
                with pytest.raises(PreventUpdate):
                    fn(*args)
            with pytest.raises(PreventUpdate):
                gate({"fp": "2"}, "All Samples", 2, "2", {"n": 1},
                     config)
        for mock in (view, rows, charts, counts):
            mock.assert_not_called()

    def test_the_sample_list_skips_a_redundant_interval_tick(self, clock):
        import dash
        from nanometa_live.app.callbacks.samples import register_samples

        app = make_callback_app(lambda a: register_samples(a, MagicMock()))
        fn = get_callback_fn(app, "available-samples")
        with patch.object(dash, "ctx", _ctx(FINGERPRINT)):
            fn({"fp": "2"}, 1, {}, [], {})
        with patch.object(dash, "ctx", _ctx(INTERVAL)), \
             pytest.raises(PreventUpdate):
            fn({"fp": "2"}, 2, {}, [], {})


def test_no_callback_calls_the_bare_debounce_timer():
    """Callbacks debounce through ``interval_tick_debounced``, which never
    discards an invocation that carries news for the tab. The bare timer
    cannot tell the two apart."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1] / "nanometa_live" / "app"
    offenders = []
    for path in root.rglob("*.py"):
        if path.name == "debounce.py":
            continue
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r"\bshould_skip_update\(", line):
                offenders.append(f"{path.relative_to(root)}:{n}")
    assert offenders == []


class TestWhatCountsAsTheIntervalTick:
    """Only ``update-interval`` is the interval tick (re-review, 2026-11-28)."""

    def test_another_id_containing_interval_is_news(self, clock):
        ctx = MagicMock(triggered_id="idle-interval-setting",
                        triggered_prop_ids={
                            "idle-interval-setting.value": "idle-interval-setting"})
        assert not debounce.fired_by_interval_only(ctx)
        assert not debounce.interval_tick_debounced(ctx, "k", 2000)
        clock["t"] += 0.1
        assert not debounce.interval_tick_debounced(ctx, "k", 2000)

    def test_the_initial_call_is_news(self, clock):
        ctx = MagicMock(triggered_id=None, triggered_prop_ids={})
        assert not debounce.interval_tick_debounced(ctx, "k", 2000)
        clock["t"] += 0.1
        assert not debounce.interval_tick_debounced(ctx, "k", 2000)

    def test_the_interval_tick_alone_is_debounced(self, clock):
        ctx = _ctx(INTERVAL)
        assert not debounce.interval_tick_debounced(ctx, "k", 2000)
        clock["t"] += 0.1
        assert debounce.interval_tick_debounced(ctx, "k", 2000)


# --------------------------------------------------------------------------- #
# The render memo: an idle tick is one fired by the interval alone
# (final review of feat/react-latency, 2026-11-28)
# --------------------------------------------------------------------------- #

#: Every non-interval Input of the callers of interval_tick_is_redundant and
#: interval_tick_is_redundant_store (classification, reports, dashboard, QC,
#: Organisms, validation, sample list). Each arrives together with an
#: interval tick when the tick and the change reach Dash in one request, and
#: the interval can be the one ``triggered_id`` names.
NON_INTERVAL_INPUTS = [
    "results-fingerprint", "run-state", "watchlist-tab-state", "tabs",
    "acknowledgements-seen",
    "dashboard-overall-status-cache",
    "selected-sample", "apply-organism-filters", "main-watchlist-store",
    "apply-classification-settings", "classification-view-type",
    "classification-levels-input", "classification-level-preset",
    "classification-color-scheme", "classification-max-taxa",
    "classification-chart-height", "classification-domains-input",
    "classification-autoscale-applied", "validation-view-mode",
    "validation-batch-selector",
]


class TestAnIdleTickIsOneFiredByTheIntervalAlone:
    @pytest.mark.parametrize("other", NON_INTERVAL_INPUTS)
    def test_a_change_with_the_interval_tick_is_not_redundant(self, other):
        debounce.mark_rendered("cb", {"fp": "1"})
        ctx = _ctx(INTERVAL, other)
        assert not debounce.interval_tick_is_redundant(ctx, "cb", {"fp": "1"}), (
            f"a change of {other} that came with the interval tick was "
            "judged an idle tick")

    @pytest.mark.parametrize("other", NON_INTERVAL_INPUTS)
    def test_the_store_variant_agrees(self, other):
        ctx = _ctx(INTERVAL, other)
        assert not debounce.interval_tick_is_redundant_store(ctx, "1", {"fp": "1"})

    def test_an_interval_tick_alone_with_nothing_new_is_redundant(self):
        debounce.mark_rendered("cb", {"fp": "1"})
        assert debounce.interval_tick_is_redundant(_ctx(INTERVAL), "cb", {"fp": "1"})
        assert debounce.interval_tick_is_redundant_store(_ctx(INTERVAL), "1", {"fp": "1"})

    def test_another_id_containing_interval_is_not_the_tick(self):
        debounce.mark_rendered("cb", {"fp": "1"})
        ctx = MagicMock(triggered_id="idle-interval-setting",
                        triggered_prop_ids={
                            "idle-interval-setting.value": "idle-interval-setting"})
        assert not debounce.interval_tick_is_redundant(ctx, "cb", {"fp": "1"})
        assert not debounce.interval_tick_is_redundant_store(ctx, "1", {"fp": "1"})

    def test_a_watchlist_toggle_with_the_interval_tick_reaches_the_panel(
            self, dashboard_app, clock):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1", 1))
        clock["t"] += 5.0
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL, WATCHLIST), "1", 2)), (
            "the watchlist toggle was discarded as an idle tick")

    def test_a_watchlist_toggle_with_the_interval_tick_reaches_the_banner(
            self, dashboard_app, clock):
        from nanometa_live.app.tabs import dashboard_tab as dt

        fn = get_callback_fn(dashboard_app, "dashboard-verdict-banner",
                             input_contains=FINGERPRINT)
        done = {"running": False, "completed": True}
        fp = {"fp": "quiet", "ts": 1.0}

        def banner(ctx, watchlist_state, shown=None):
            with patch.object(dt, "ctx", ctx):
                return fn(fp, watchlist_state, 7, "x", {"analysis_name": "x"},
                          done, None, shown)

        assert _rendered(lambda: banner(_ctx(INTERVAL), 1))
        # The idle tick is still skipped...
        assert not _rendered(lambda: banner(_ctx(INTERVAL), 1, "quiet"))
        # ...but a toggle that came with it is not.
        assert _rendered(lambda: banner(_ctx(INTERVAL, WATCHLIST), 2,
                                        "quiet")), (
            "the watchlist toggle was discarded as an idle tick while no "
            "run was active")
