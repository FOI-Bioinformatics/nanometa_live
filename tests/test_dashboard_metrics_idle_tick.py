"""The Dashboard's two tiles skip an idle interval tick and compute no quality.

Final review of plan 3b, M2: ``update_dashboard_metrics`` called
``gather_dashboard`` on every interval tick in every tab, which also computed
the Sample Quality card (NanoPlot and QC statistics) and discarded it; its
``dashboard-data-cache`` State was unused. The callback now takes the render
memo's gate (``interval_tick_is_redundant``, keyed on the results
fingerprint and the selected sample) and asks the view for the tiles only.
"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils import debounce
from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.callback

CACHE = "dashboard-overall-status-cache"
INTERVAL = "update-interval"
SAMPLE = "selected-sample"
FRAME = pd.DataFrame({
    "%": [50.0, 50.0], "cumul_reads": [500, 500], "reads": [0, 500],
    "rank": ["R", "S"], "taxid": [1, 666], "name": ["root", "Testus a"],
})


def _ctx(*fired):
    props = {f"{cid}.{'n_intervals' if cid == INTERVAL else 'data'}": cid
             for cid in fired}
    return MagicMock(triggered_id=fired[0], triggered_prop_ids=props,
                     triggered=[{"prop_id": p} for p in props])


@pytest.fixture(autouse=True)
def clean_memos():
    debounce._debounce_timestamps.clear()
    debounce._render_fp.clear()
    yield
    debounce._debounce_timestamps.clear()
    debounce._render_fp.clear()


@pytest.fixture
def metrics(tmp_path):
    from nanometa_live.app.tabs import dashboard_tab as dt
    from nanometa_live.viewmodels import dashboard as dv
    app = make_callback_app(dt.register_dashboard_callbacks)
    fn = get_callback_fn(app, "dashboard-sequences-count")
    calls = {"load": 0, "quality": 0}

    def load(*_a, **_k):
        calls["load"] += 1
        return FRAME

    def quality(*_a, **_k):
        calls["quality"] += 1
        raise AssertionError("the tiles computed the quality card")

    def run(fired, fp, sample="All Samples"):
        cache = {"_main_dir": str(tmp_path)}
        with patch.object(dt, "ctx", _ctx(*fired)), \
                patch.object(dv, "load_kraken_data", load), \
                patch.object(dv, "gather_quality", quality):
            try:
                return fn(cache, sample, 1, {}, [], {"fp": fp})
            except PreventUpdate:
                return None

    return run, calls


def test_an_idle_interval_tick_does_no_load(metrics):
    run, calls = metrics
    assert run([CACHE], "a") is not None
    assert calls["load"] == 1
    assert run([INTERVAL], "a") is None
    assert calls["load"] == 1


def test_news_with_the_interval_tick_renders(metrics):
    run, calls = metrics
    assert run([CACHE], "a") is not None
    assert run([INTERVAL, CACHE], "a") is not None
    assert run([INTERVAL, SAMPLE], "a", sample="barcode01") is not None
    assert calls["load"] == 3


def test_an_interval_tick_after_the_results_moved_renders(metrics):
    run, calls = metrics
    assert run([CACHE], "a") is not None
    assert run([INTERVAL], "b") is not None
    assert calls["load"] == 2


def test_the_tiles_compute_no_quality(metrics):
    run, calls = metrics
    sequences, organisms, data = run([CACHE], "a")
    assert calls["quality"] == 0
    assert (data["reads"], data["organisms"]) == (500, 1)


def test_the_unused_cache_state_is_gone():
    import inspect
    from nanometa_live.app.tabs import dashboard_tab as dt
    source = inspect.getsource(dt)
    decorator = source.split("def update_dashboard_metrics(")[0]
    decorator = decorator[decorator.rindex("@app.callback("):]
    assert 'State("dashboard-data-cache"' not in decorator
