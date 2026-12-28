"""The idle-tick gate must not discard news for a tab, nor a lost render.

The Dash process serves every open tab. An invocation that carries news for
its tab (its own ``results-fingerprint`` or ``run-state`` Store, or another
Store the tab wrote, among the triggers) renders; only an invocation fired by
the interval tick alone, with the fingerprint the tab's own Store says it
last rendered, is skipped (``interval_tick_is_redundant_store``).

Found when the hub's active tick floor went from 2 s to 1 s (2026-11-28):
one freshly written report makes the hub publish ``results.changed`` twice,
1.01 s apart, and a 2 s process-wide debounce on the alert panel and the
quality card dropped the second refresh every time; the second tab's
refresh for the same change was dropped at any floor. Until 2026-12-15 the
gate also read a process-wide render memo, stamped before the browser had
the answer: when dash-renderer discarded that answer, the tab stayed stale
for up to 120 s (on CI of PR #104: the alert panel, the banner and the
Reports tab). Every results-driven callback now keeps what it rendered in a
Store of its tab, written with the render, and no callback uses a timer.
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
    def test_both_reach_the_alert_panel(self, dashboard_app):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1"))
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second results change, 1 s after the first, was discarded")

    def test_both_reach_the_quality_card(self, dashboard_app):
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "1"))
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second results change, 1 s after the first, was discarded")

    def test_a_change_that_arrives_with_the_interval_tick_reaches_the_panel(
            self, dashboard_app):
        # The interval tick caused the fingerprint change and is listed first.
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1"))
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL, FINGERPRINT), "2"))

    def test_a_second_watchlist_toggle_reaches_the_panel(self, dashboard_app):
        # A toggle changes the tab's watchlist-tab-state, not the fingerprint;
        # a dropped toggle left the panel on the previous watchlist until the
        # render memo expired (120 s), because every later interval tick
        # carried the fingerprint the memo already held.
        assert _rendered(lambda: _panel(dashboard_app, _ctx(WATCHLIST), "1", 1))
        assert _rendered(lambda: _panel(dashboard_app, _ctx(WATCHLIST), "1", 2))


# --------------------------------------------------------------------------- #
# Two tabs: the same change reaches both within milliseconds
# --------------------------------------------------------------------------- #

class TestTheSameChangeInTwoTabs:
    def test_the_alert_panel_renders_in_both(self, dashboard_app):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2")), (
            "the second tab's refresh for the same change was discarded")

    def test_the_quality_card_renders_in_both(self, dashboard_app):
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2"))
        assert _rendered(lambda: _quality(dashboard_app, _ctx(FINGERPRINT), "2"))

    def test_the_sample_list_renders_in_both(self):
        import dash
        from nanometa_live.app.callbacks.samples import register_samples

        app = make_callback_app(lambda a: register_samples(a, MagicMock()))
        fn = get_callback_fn(app, "available-samples")
        with patch.object(dash, "ctx", _ctx(FINGERPRINT)):
            assert fn({"fp": "2"}, 1, {}, [], {}, None) == (
                ["All Samples"], {}, "2")
        # The second tab's change came with its interval tick, listed first.
        with patch.object(dash, "ctx", _ctx(INTERVAL, FINGERPRINT)):
            try:
                result = fn({"fp": "2"}, 2, {}, [], {}, None)
            except PreventUpdate:
                result = None
        assert result == (["All Samples"], {}, "2"), (
            "the second tab's sample list kept its previous value because "
            "the first tab had rendered this fingerprint")


# --------------------------------------------------------------------------- #
# What the debounce and the memo are for is kept
# --------------------------------------------------------------------------- #

class TestAnIntervalTickWithNothingNewIsStillSkipped:
    def test_the_alert_panel_skips_a_redundant_interval_tick(self, dashboard_app):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        from nanometa_live.app.tabs import dashboard_tab as dt
        with patch.object(dt, "load_kraken_data") as load:
            assert not _rendered(lambda: _panel(
                dashboard_app, _ctx(INTERVAL), "2", shown="2"))
        load.assert_not_called()

    def test_an_interval_tick_after_a_lost_render_renders(self, dashboard_app):
        """The panel rendered fingerprint "2", and dash-renderer discarded
        that answer (a newer request of the same callback was sent before it
        came back), so the tab's Store still holds what it held before. The
        next interval tick, at once or later, renders: it does not ask what
        the process last built. With the process-wide memo and its 2 s
        debounce, a freshly opened tab kept no cards for 60 s on CI (PR
        #104, 2026-12-14)."""
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "2"))
        assert _rendered(lambda: _panel(dashboard_app, _ctx(INTERVAL), "2"))
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL), "2", shown="1"))

    def test_the_reports_tab_renders_after_a_lost_render(self):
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

    def test_the_banner_renders_after_a_lost_render(self, dashboard_app):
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

    def test_the_qc_callbacks_render_after_a_lost_render(self, tmp_path):
        """Each QC callback keeps what it rendered in its own Store of the
        tab (qc_tab._rendered), so a discarded answer is drawn again at
        the next interval tick."""
        from nanometa_live.app.tabs import qc_tab

        app = make_callback_app(qc_tab.register_qc_callbacks)
        config = {"results_output_directory": str(tmp_path)}
        gated = ({"fp": "2"}, "All Samples", 1, "qc-tab", config, {})
        cases = [
            ("cumul-reads-graph", gated),
            ("qc-charts-caption", ({"fp": "2"}, 1, "qc-tab", config)),
            ("per-sample-table", gated),
            ("base-quality-card-container", gated),
            ("read-statistics-card-container", gated),
            ("qc-after-filtering-source", gated),
            ("qc-stage-strip", ({"fp": "2"}, "All Samples", 1, config, {})),
            ("qc-action-guidance-container",
             ({"fp": "2"}, "All Samples", 1, config, {})),
        ]
        for output, args in cases:
            fn = get_callback_fn(app, output)
            with patch.object(qc_tab, "ctx", _ctx(FINGERPRINT)):
                assert fn(*args, None)[-1] == "2", output
            with patch.object(qc_tab, "ctx", _ctx(INTERVAL)):
                assert _rendered(lambda: fn(*args, None)), output
                assert not _rendered(lambda: fn(*args, "2")), output

    def test_the_taxonomy_chart_renders_after_a_lost_render(self):
        from nanometa_live.app.tabs import classification_tab as ct

        app = make_callback_app(ct.register_classification_callbacks)
        fn = get_callback_fn(app, "classification-plot.figure")

        def draw(ctx, shown):
            with patch.object(ct, "ctx", ctx), \
                    patch.object(ct, "gather_taxonomy"), \
                    patch.object(ct, "_has_output", return_value=True), \
                    patch.object(ct, "render_taxonomy",
                                 return_value=("fig", "info", {})):
                return fn({"fp": "2"}, None, "sankey", "All Samples", ["S"],
                          "standard", "lineage", "10", "auto", ["Bacteria"],
                          None, 1, "classification-tab", 10, CONFIG, {},
                          ["All Samples"], {}, shown)

        assert draw(_ctx(FINGERPRINT), None) == ("fig", "info", {}, "2")
        assert _rendered(lambda: draw(_ctx(INTERVAL), None))
        assert not _rendered(lambda: draw(_ctx(INTERVAL), "2"))

    def test_the_status_cache_renders_after_a_lost_render(self, dashboard_app):
        fn = get_callback_fn(dashboard_app, "dashboard-overall-status-cache")
        from nanometa_live.app.tabs import dashboard_tab as dt

        def compute(ctx, shown):
            with patch.object(dt, "ctx", ctx):
                return fn({"fp": "2"}, 1, "standby", {}, {}, [], shown)

        assert compute(_ctx(FINGERPRINT), None)[-1] == "2"
        assert _rendered(lambda: compute(_ctx(INTERVAL), None))
        assert not _rendered(lambda: compute(_ctx(INTERVAL), "2"))
        # A run-state change is news whatever the Store holds.
        assert _rendered(lambda: compute(_ctx(INTERVAL, "run-state"), "2"))

    def test_the_sample_list_scans_again_after_a_lost_answer(self):
        import dash
        from nanometa_live.app.callbacks.samples import register_samples

        app = make_callback_app(lambda a: register_samples(a, MagicMock()))
        fn = get_callback_fn(app, "available-samples")
        with patch.object(dash, "ctx", _ctx(INTERVAL)):
            # Nothing changed, but the tab had not recorded the scan: the
            # Stores stay as they are and the scan is recorded.
            assert fn({"fp": "2"}, 2, {}, ["All Samples"], {}, None) == (
                dash.no_update, dash.no_update, "2")

    def test_the_qc_tab_skips_a_redundant_interval_tick(self, tmp_path):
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
            shown = [fn(*args, None)[-1] for fn, args in calls]
        assert shown == ["2", "2", "2"]
        with patch.object(qc_tab, "ctx", _ctx(INTERVAL)), \
             patch.object(qc_tab, "gather_qc") as view, \
             patch.object(qc_tab, "gather_qc_table") as rows, \
             patch.object(qc_tab, "gather_qc_charts") as charts, \
             patch.object(qc_tab, "load_chopper_counts") as counts:
            for fn, args in calls:
                with pytest.raises(PreventUpdate):
                    fn(*args, "2")
            with pytest.raises(PreventUpdate):
                gate({"fp": "2"}, "All Samples", 2, "2", {"n": 1},
                     config)
        for mock in (view, rows, charts, counts):
            mock.assert_not_called()

    def test_the_sample_list_skips_a_redundant_interval_tick(self):
        import dash
        from nanometa_live.app.callbacks.samples import register_samples

        app = make_callback_app(lambda a: register_samples(a, MagicMock()))
        fn = get_callback_fn(app, "available-samples")
        with patch.object(dash, "ctx", _ctx(FINGERPRINT)):
            shown = fn({"fp": "2"}, 1, {}, [], {}, None)[-1]
        with patch.object(dash, "ctx", _ctx(INTERVAL)), \
             pytest.raises(PreventUpdate):
            fn({"fp": "2"}, 2, {}, [], {}, shown)


def test_no_callback_keeps_a_process_wide_render_memo_or_timer():
    """What a tab rendered is kept in that tab's Store. A process-wide
    memo recorded renders the browser never applied, and a process-wide
    timer dropped the tick that replaces a lost answer (2026-12-15)."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1] / "nanometa_live" / "app"
    pattern = re.compile(
        r"\b(mark_rendered|interval_tick_is_redundant|interval_render_is_redundant"
        r"|interval_tick_debounced|should_skip_update)\b")
    offenders = []
    for path in root.rglob("*.py"):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(root)}:{n}")
    assert offenders == []


class TestWhatCountsAsTheIntervalTick:
    """Only ``update-interval`` is the interval tick (re-review, 2026-11-28)."""

    def test_another_id_containing_interval_is_news(self):
        ctx = MagicMock(triggered_id="idle-interval-setting",
                        triggered_prop_ids={
                            "idle-interval-setting.value": "idle-interval-setting"})
        assert not debounce.fired_by_interval_only(ctx)
        assert not debounce.interval_tick_is_redundant_store(ctx, "1", {"fp": "1"})

    def test_the_initial_call_is_news(self):
        ctx = MagicMock(triggered_id=None, triggered_prop_ids={})
        assert not debounce.fired_by_interval_only(ctx)
        assert not debounce.interval_tick_is_redundant_store(ctx, "1", {"fp": "1"})

    def test_the_interval_tick_alone_is_the_tick(self):
        assert debounce.fired_by_interval_only(_ctx(INTERVAL))
        assert debounce.interval_tick_is_redundant_store(
            _ctx(INTERVAL), "1", {"fp": "1"})


# --------------------------------------------------------------------------- #
# The render memo: an idle tick is one fired by the interval alone
# (final review of feat/react-latency, 2026-11-28)
# --------------------------------------------------------------------------- #

#: Every non-interval Input of the callers of interval_tick_is_redundant_store
#: (classification, reports, dashboard, QC,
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
        ctx = _ctx(INTERVAL, other)
        assert not debounce.interval_tick_is_redundant_store(
            ctx, "1", {"fp": "1"}), (
            f"a change of {other} that came with the interval tick was "
            "judged an idle tick")

    def test_an_interval_tick_alone_with_nothing_new_is_redundant(self):
        assert debounce.interval_tick_is_redundant_store(
            _ctx(INTERVAL), "1", {"fp": "1"})

    def test_a_watchlist_toggle_with_the_interval_tick_reaches_the_panel(
            self, dashboard_app):
        assert _rendered(lambda: _panel(dashboard_app, _ctx(FINGERPRINT), "1", 1))
        assert _rendered(lambda: _panel(
            dashboard_app, _ctx(INTERVAL, WATCHLIST), "1", 2)), (
            "the watchlist toggle was discarded as an idle tick")

    def test_a_watchlist_toggle_with_the_interval_tick_reaches_the_banner(
            self, dashboard_app):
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
