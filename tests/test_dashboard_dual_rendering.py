"""The Dash Dashboard is rendered from the Dashboard's view models.

The tiles (``update_dashboard_metrics``), the Sample Quality card
(``update_quality_card``), the sample table (``update_dashboard_sample_table``),
the waiting banner (``toggle_waiting_banner``) and the header throughput tile
(``update_throughput_tile``) render ``viewmodels/dashboard.py`` and
``viewmodels/throughput.py``; the HTTP API serialises the same views. What
the Dash tab shows must therefore be what the API states for the same results
folder, and no callback may load a report or decide a state itself.

Rendering from the views changes what Dash shows only by the recorded
corrections, each pinned below under "Corrections": a number that was not
measured is Dash's "not available" mark ("--"), never 0 (parity rows DASH-43,
DASH-54), and a run start that cannot be read gives no elapsed text (DASH-19).
"""

import inspect
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dash import html

from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.organism_trees import backdate, scale_watchlist, write_results_tree
from tests.test_api_dashboard import (  # noqa: F401
    _build, _get, _install_watchlist, _isolated,
)
from tests.test_reports_helpers import _all_text

pytestmark = pytest.mark.unit

SAMPLES = ["barcode01", "barcode02", "barcode03"]
NOT_AVAILABLE = "--"


@pytest.fixture(scope="module")
def app():
    return make_callback_app(register_dashboard_callbacks)


def _nanostats(results, sample, mean_q):
    d = Path(results) / "nanoplot" / sample
    d.mkdir(parents=True, exist_ok=True)
    (d / "NanoStats.txt").write_text(
        f"Mean read length: 1,000.0\nMean read quality: {mean_q}\n"
        f"Number of reads: 1,000\nTotal bases: 1,000,000\n"
        f"Read length N50: 1,200\n")


@pytest.fixture
def tree(_isolated, monkeypatch, tmp_path):
    """Three samples of 200 species carrying 3 watched organisms; NanoPlot
    figures for two of them; barcode03 a declared negative control."""
    watched = scale_watchlist(3)
    results = write_results_tree(tmp_path / "a", SAMPLES, 200, 20, 5,
                                 watched=watched, settled=False)
    for i, sample in enumerate(SAMPLES[:2]):
        _nanostats(results, sample, 16.0 + i)
    backdate(results)
    _install_watchlist(monkeypatch, _isolated, watched)
    config = {"results_output_directory": str(results),
              "negative_control_samples": ["barcode03"],
              "min_reads_for_validation": 10}
    return results, config


STATUS = {"running": False, "completed": True,
          "pipeline_status": "completed"}


def _cache(app, config, status, available):
    """``dashboard-overall-status-cache`` as its callback writes it."""
    fn = get_callback_fn(app, "dashboard-overall-status-cache")
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    with patch.object(dash_mod, "ctx", fake):
        return fn(f"fp-{uuid.uuid4()}", 0, None, config, status, available)


def _available(results):
    from nanometa_live.core.utils.sample_detector import get_available_samples
    return get_available_samples(str(results))


def _dash_tiles(app, cache, sample, config, available):
    fn = get_callback_fn(app, "dashboard-sequences-count")
    seq, org, _data = fn(cache, sample, 0, config, available, None)
    return seq, org


def _api_view(config, sample=None):
    client, _hub = _build(**config)
    path = "/dashboard" if sample is None else f"/samples/{sample}/dashboard"
    return _get(client, path)["view"]


def _shown(n, thousands=True):
    if n is None:
        return NOT_AVAILABLE
    return f"{n:,}" if thousands else str(n)


# --------------------------------------------------------------------------- #
# Tiles, quality card, table
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("sample", [None, "All Samples", "barcode01",
                                    "barcode03"])
def test_the_tiles_show_what_the_api_states(app, tree, sample):
    results, config = tree
    available = _available(results)
    cache = _cache(app, config, STATUS, available)
    seq, org = _dash_tiles(app, cache, sample, config, available)
    view = _api_view(config, None if sample in (None, "All Samples")
                     else sample)
    assert view["state"] == "ok"
    assert (seq, org) == (_shown(view["sequences_analysed"]),
                          _shown(view["organisms_found"], thousands=False))


def _quality(app, config, status=STATUS):
    fn = get_callback_fn(app, "dashboard-quality-card-content")
    children = fn("fp", config, status)
    return [_all_text(c).strip() for c in children]


def test_the_quality_card_shows_what_the_api_states(app, tree):
    results, config = tree
    card = _api_view(config)["quality"]
    assert card["level"] == "good" and card["mean_q_text"].startswith("Q16.")
    assert _quality(app, config) == [
        "", card["label"], card["mean_q_text"], "Sample Quality"]


def test_a_quality_card_without_a_value_shows_the_apis_mark(app, _isolated,
                                                             tmp_path):
    results = write_results_tree(tmp_path / "q", SAMPLES, 50, 10, 3)
    config = {"results_output_directory": str(results)}
    card = _api_view(config)["quality"]
    assert (card["level"], card["label"]) == ("pending", NOT_AVAILABLE)
    assert _quality(app, config) == ["", NOT_AVAILABLE, "Sample Quality"]


def _dash_table(app, cache, config):
    fn = get_callback_fn(app, "dashboard-sample-count")
    return fn(cache, config)


def _row_texts(row):
    return (row["sample"], row["status"], row["quality"], row["reads"],
            row["organisms"], row["bases"], row["n50"], row["class_rate"])


def _api_row_texts(row):
    return (row["sample"], row["status_label"], row["grade_label"],
            _shown(row["reads"]),
            NOT_AVAILABLE if row["species"] is None else row["species"],
            row["bases_text"], row["n50_text"], row["match_rate_text"])


def test_the_table_shows_what_the_api_states(app, tree):
    results, config = tree
    available = _available(results)
    rows, count = _dash_table(app, _cache(app, config, STATUS, available),
                              config)
    client, _hub = _build(**config)
    api = _get(client, "/dashboard/samples")["rows"]
    assert count == f"{len(api)} samples" == "3 samples"
    assert [_row_texts(r) for r in rows] == [_api_row_texts(r) for r in api]


# --------------------------------------------------------------------------- #
# Corrections: a number that was not measured is "--", never 0
# --------------------------------------------------------------------------- #

def test_a_sample_not_measured_shows_the_mark_in_tiles_and_table(
        app, tree):
    results, config = tree
    (Path(results) / "kraken2" / "barcode99").mkdir()
    available = _available(results) + ["barcode99"]
    cache = _cache(app, config, STATUS, available)
    assert _dash_tiles(app, cache, "barcode99", config, available) == (
        NOT_AVAILABLE, NOT_AVAILABLE)
    rows, _count = _dash_table(app, cache, config)
    [row] = [r for r in rows if r["sample"] == "barcode99"]
    assert (row["status"], row["reads"], row["organisms"]) == (
        "Processing", NOT_AVAILABLE, NOT_AVAILABLE)


def test_without_results_the_tiles_show_the_mark(app, _isolated, tmp_path):
    config = {"results_output_directory": str(tmp_path / "none")}
    view = _api_view(config)
    assert view["state"] == "no_results"
    assert _dash_tiles(app, None, "All Samples", config, ["All Samples"]) == (
        NOT_AVAILABLE, NOT_AVAILABLE)
    assert _dash_table(app, None, config) == ([], "0 samples")


def test_a_failed_load_shows_the_mark_not_zero(app, tree, monkeypatch):
    from nanometa_live.viewmodels import dashboard as dv
    results, config = tree
    available = _available(results)
    cache = _cache(app, config, STATUS, available)

    def boom(*_a, **_k):
        raise RuntimeError("unreadable")

    monkeypatch.setattr(dv, "load_kraken_data", boom)
    assert _dash_tiles(app, cache, "barcode01", config, available) == (
        NOT_AVAILABLE, NOT_AVAILABLE)


# --------------------------------------------------------------------------- #
# The waiting banner
# --------------------------------------------------------------------------- #

def _waiting(app, fingerprint, status):
    fn = get_callback_fn(app, "waiting-banner-container")
    style, elapsed = fn(fingerprint, status, 0)
    return style.get("display") == "block", elapsed


def _started(seconds_ago):
    return (datetime.now() - timedelta(seconds=seconds_ago)).isoformat()


def test_the_waiting_banner_states_the_views_sentence_and_elapsed_time(app):
    from nanometa_live.viewmodels.dashboard import (
        WAITING_MAX_S, waiting_elapsed_label, waiting_sentence)
    now = time.time()
    status = {"running": True, "start_time": _started(65)}
    shown, elapsed = _waiting(app, {"first_batch_seen": False}, status)
    assert shown
    assert waiting_sentence(running=True, run_started_at=now - 65, now=now,
                            first_batch=False) is not None
    assert elapsed in (f"elapsed: {waiting_elapsed_label(65)}",
                       f"elapsed: {waiting_elapsed_label(66)}")
    # The view's cut-off, the first batch and a stopped run hide it.
    late = {"running": True, "start_time": _started(WAITING_MAX_S + 1)}
    assert _waiting(app, {"first_batch_seen": False}, late) == (False, "")
    assert _waiting(app, {"first_batch_seen": True}, status) == (False, "")
    assert _waiting(app, {"first_batch_seen": False},
                    {"running": False}) == (False, "")


def test_an_unreadable_start_gives_no_elapsed_text(app):
    """Correction (DASH-19): Dash showed "elapsed: 0m 00s" for a start it
    could not read, a time it did not measure. As before, no cut-off."""
    status = {"running": True, "start_time": "not a time"}
    assert _waiting(app, {"first_batch_seen": False}, status) == (True, "")


def test_the_waiting_words_have_one_definition():
    from nanometa_live.app.components import waiting_banner
    from nanometa_live.viewmodels.dashboard import (
        WAITING_DETAIL, WAITING_SENTENCE)
    text = _all_text(waiting_banner.waiting_for_first_batch_banner())
    assert WAITING_SENTENCE in text and WAITING_DETAIL in text
    for module in (waiting_banner, dash_mod):
        source = inspect.getsource(module)
        assert "Waiting for first batch" not in source
        assert "600" not in source.split("def toggle_waiting_banner")[-1][:2500]
        assert "Typically 30 to 90" not in source


# --------------------------------------------------------------------------- #
# The throughput tile
# --------------------------------------------------------------------------- #

def test_the_throughput_tile_shows_the_views_text(app, monkeypatch):
    from nanometa_live.app.utils.throughput import STALL_THRESHOLD_S
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    fn = get_callback_fn(app, "throughput-buffer.data")
    config = {"results_output_directory": "/r"}
    buf = ThroughputBuffer()
    store = {"ticks": [], "reads_per_min": None, "files_per_min": None,
             "stalled_since": None}
    t0 = 1_000_000.0
    seen = set()
    for now, files, reads, running in [
            (t0, 0, 0, False), (t0 + 10, 0, 0, True),
            (t0 + 13, 2, 1500, True), (t0 + 20, 5, 4200, True),
            (t0 + 30, 5, 4200, True),
            (t0 + 30 + STALL_THRESHOLD_S + 5, 5, 4200, True)]:
        status = {"running": running, "files_processed": files}
        monkeypatch.setattr(dash_mod.time, "time", lambda now=now: now)
        children, class_name, store = fn(None, 1, store, status,
                                         {"total_reads": reads}, config)
        buf.advance(status, now, "/r", total_reads=reads)
        view = buf.view(now)
        seen.add(view.state)
        assert " ".join(_all_text(html.Div(children)).split()) == view.text
        assert ("stalled" in class_name) == (view.state == "stalled")
    assert seen == {"idle", "normal", "stalled"}


def test_a_missing_status_cache_keeps_the_last_total(app, monkeypatch):
    """The view's rule: a total that was not determined is not a drop to
    zero (Dash's tile read the missing cache as 0 reads)."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    fn = get_callback_fn(app, "throughput-buffer.data")
    config = {"results_output_directory": "/r"}
    store, t0 = {}, 2_000_000.0
    for i, cache in enumerate([{"total_reads": 100}, None,
                               {"total_reads": 160}]):
        monkeypatch.setattr(dash_mod.time, "time", lambda t=t0 + 10 * i: t)
        children, _cls, store = fn(None, i, store, {"running": True},
                                   cache, config)
    restored = ThroughputBuffer.from_store(store)
    assert [t["reads"] for t in restored.to_store()["ticks"]] == [100, 100,
                                                                    160]


# --------------------------------------------------------------------------- #
# No callback loads a report or decides a state itself
# --------------------------------------------------------------------------- #

#: The callbacks that render a view, and what each must call.
RENDERERS = {
    "update_quality_card": "gather_quality(",
    "update_dashboard_metrics": "gather_dashboard(",
    "update_dashboard_sample_table": "gather_sample_table(",
    "toggle_waiting_banner": "waiting_sentence(",
    "update_throughput_tile": "ThroughputBuffer",
}

LOADERS = ("load_kraken_data", "load_nanoplot_stats", "get_qc_stats",
           "load_seqkit_stats", "count_organisms_found",
           "get_classification_stats", "_collect_samples_data",
           "first_batch_seen", "advance_throughput", "compute_rates",
           "mean_q_level", "fromisoformat")


def _body(name):
    source = inspect.getsource(dash_mod.register_dashboard_callbacks)
    return source.split(f"def {name}(")[1].split("@app.callback")[0]


@pytest.mark.parametrize("name", sorted(RENDERERS))
def test_each_renderer_calls_its_view_model_and_no_loader(name):
    body = _body(name)
    assert RENDERERS[name] in body
    for loader in LOADERS:
        assert f"{loader}(" not in body, (name, loader)


# --------------------------------------------------------------------------- #
# The general alerts list
# --------------------------------------------------------------------------- #

def _dash_alerts(app, cache, config, available):
    fn = get_callback_fn(app, "dashboard-alerts-panel")
    return fn(cache, config, available)


def _dash_items(panel):
    """(heading, icon, message, time) of each listed notice, and the
    hidden-count sentence of each group, in order."""
    items, heading = [], None
    for item in panel.children:
        child = item.children
        if not isinstance(child, list):
            text = _all_text(child).strip()
            if "more watched organisms" in text:
                items.append((heading, "hidden", text, ""))
            else:
                heading = text
            continue
        icon_el, span = child[0].children
        icon = [c for c in icon_el.className.split()
                if c.startswith("bi-")][0]
        items.append((heading, icon, span.children, child[1].children))
    return items


def _api_items(groups):
    items = []
    for g in groups:
        for n in g["notices"]:
            items.append((g["heading"], n["icon"], n["message"],
                          n["at_text"]))
        if g["hidden_text"]:
            items.append((g["heading"], "hidden", g["hidden_text"], ""))
    return items


#: The badge colour of each most severe level (Dash's palette).
BADGE = {"critical": "danger", "warning": "warning", "info": "info",
         "success": "success", None: "secondary"}


def test_the_alerts_list_shows_what_the_api_states(app, tree):
    results, config = tree
    available = _available(results)
    client, _hub = _build(**config)
    body = _get(client, "/run/notices")
    panel, count, colour = _dash_alerts(
        app, _cache(app, config, STATUS, available), config, available)
    assert _dash_items(panel) == _api_items(body["groups"])
    assert count == str(body["count"]) and body["count"] > 0
    assert colour == BADGE[body["level"]] == "danger"


def test_dash_and_the_api_share_one_computation(app, tree, monkeypatch):
    """One computation per (folder, epoch, signature): Dash passes the
    sample list in the API's order and the status the cache was built
    with, so the engine runs once and its history advances once."""
    from nanometa_live.core.utils.alert_engine import AlertEngine
    results, config = tree
    calls = []
    real = AlertEngine.generate_alerts

    def counting(self, *args, **kwargs):
        calls.append(1)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(AlertEngine, "generate_alerts", counting)
    client, _hub = _build(**config)
    body = _get(client, "/run/notices")       # the hub's tick sets the epoch
    available = _available(results)
    panel, _count, _colour = _dash_alerts(
        app, _cache(app, config, STATUS, available), config, available)
    assert _dash_items(panel) == _api_items(body["groups"])
    assert len(calls) == 1


def test_without_a_list_dash_shows_no_active_alerts(app, _isolated):
    client, _hub = _build()
    body = _get(client, "/run/notices")
    assert (body["groups"], body["count"]) == ([], 0)
    panel, count, colour = _dash_alerts(app, None, None, ["All Samples"])
    assert "No Active Alerts" in _all_text(panel)
    assert (count, colour) == ("0", "secondary")


def test_a_failed_computation_is_the_views_critical_notice(app, tree,
                                                           monkeypatch):
    """Correction (notices.py): Dash showed its idle "No Active Alerts" or
    "Error loading dashboard data" when the status computation failed; it
    renders the view's one critical notice that says why."""
    from nanometa_live.viewmodels import notices as nv
    results, config = tree
    available = _available(results)
    cache = _cache(app, config, STATUS, available)

    def boom(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(nv, "_compute", boom)
    panel, count, colour = _dash_alerts(app, cache, config, available)
    [(heading, icon, message, _time)] = _dash_items(panel)
    assert (heading, icon) == ("Pipeline Alerts", nv.LEVEL_ICONS["critical"])
    assert message == nv.ERROR_MESSAGE.format(error="boom")
    assert (count, colour) == ("1", "danger")


def test_the_pathogen_group_is_capped_with_the_panels_sentence(
        app, _isolated, monkeypatch, tmp_path):
    """Correction (DASH-62): Dash listed every pathogen notice; it lists
    the alert panel's 30 and states the rest in the panel's words, while
    the badge counts every notice."""
    watched = scale_watchlist(34)
    results = write_results_tree(tmp_path / "t", ["barcode01"], 60, 8, 3,
                                 watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    config = {"results_output_directory": str(results),
              "min_reads_for_validation": 10}
    client, _hub = _build(**config)
    body = _get(client, "/run/notices")
    available = _available(results)
    panel, count, _colour = _dash_alerts(
        app, _cache(app, config, STATUS, available), config, available)
    items = _dash_items(panel)
    assert items == _api_items(body["groups"])
    pathogen = [i for i in items if i[0] == "Pathogen Alerts"]
    assert len(pathogen) == 31 and pathogen[-1][1] == "hidden"
    assert pathogen[-1][2].startswith("...and 4 more watched organisms")
    assert count == str(body["count"])


def test_the_alerts_callback_renders_the_notices_view():
    body = _body("update_dashboard_alerts")
    assert "gather_notices(" in body
    for name in ("_generate_alerts(", "create_alerts_list(",
                 "_get_alerts_badge_color(", "get_alert_engine("):
        assert name not in body, name
