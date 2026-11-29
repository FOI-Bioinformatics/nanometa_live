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
import re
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
from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    more_trees, world,
)
from tests.test_reports_helpers import _all_text
from tests.test_viewmodels_pathogen_report import (  # noqa: F401
    ORACLE_CASES, _dash_texts, tree,
)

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
def dash_tree(_isolated, monkeypatch, tmp_path):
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
    # Fired by the status cache (the tiles' gate reads the context).
    fired = MagicMock(triggered_id="dashboard-overall-status-cache",
                      triggered_prop_ids={
                          "dashboard-overall-status-cache.data":
                              "dashboard-overall-status-cache"})
    with patch.object(dash_mod, "ctx", fired):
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
def test_the_tiles_show_what_the_api_states(app, dash_tree, sample):
    results, config = dash_tree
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


def test_the_quality_card_shows_what_the_api_states(app, dash_tree):
    results, config = dash_tree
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


def test_the_table_shows_what_the_api_states(app, dash_tree):
    results, config = dash_tree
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
        app, dash_tree):
    results, config = dash_tree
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


def test_a_failed_load_shows_the_mark_not_zero(app, dash_tree, monkeypatch):
    from nanometa_live.viewmodels import dashboard as dv
    results, config = dash_tree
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


def test_a_rate_not_yet_measured_reads_the_same_on_both(app, monkeypatch,
                                                        test_datasets):
    """Final review of plan 3b, M1: two ticks further apart than the rate
    window give the normal state without a measured rate. Dash's tile and
    the API's run.status say "--- reads/min", never "0 reads/min"."""
    from tests.test_api_endpoints import _endpoint_with_view
    fn = get_callback_fn(app, "throughput-buffer.data")
    config = {"results_output_directory": "/r"}
    store = {}
    steps = [(1_000.0, 0, 0), (1_050.0, 3, 2500)]
    for now, files, reads in steps:
        monkeypatch.setattr(dash_mod.time, "time", lambda now=now: now)
        children, _cls, store = fn(
            None, 1, store, {"running": True, "files_processed": files},
            {"total_reads": reads}, config)
    shown = " ".join(_all_text(html.Div(children)).split())
    body = _endpoint_with_view(test_datasets, steps)
    assert body["state"] == "normal"
    assert (body["reads_per_min"], body["reads_text"]) == (
        None, "--- reads/min")
    assert shown == body["text"] == "--- reads/min --- files/min"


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


def test_the_alerts_list_shows_what_the_api_states(app, dash_tree):
    results, config = dash_tree
    available = _available(results)
    client, _hub = _build(**config)
    body = _get(client, "/run/notices")
    panel, count, colour = _dash_alerts(
        app, _cache(app, config, STATUS, available), config, available)
    assert _dash_items(panel) == _api_items(body["groups"])
    assert count == str(body["count"]) and body["count"] > 0
    assert colour == BADGE[body["level"]] == "danger"


def test_dash_and_the_api_share_one_computation(app, dash_tree, monkeypatch):
    """One computation per (folder, epoch, signature): Dash passes the
    sample list in the API's order and the status the cache was built
    with, so the engine runs once and its history advances once."""
    from nanometa_live.core.utils.alert_engine import AlertEngine
    results, config = dash_tree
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


def test_a_failed_computation_is_the_views_critical_notice(app, dash_tree,
                                                           monkeypatch):
    """Correction (notices.py): Dash showed its idle "No Active Alerts" or
    "Error loading dashboard data" when the status computation failed; it
    renders the view's one critical notice that says why."""
    from nanometa_live.viewmodels import notices as nv
    results, config = dash_tree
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


# --------------------------------------------------------------------------- #
# The Pathogen Report dialog: every opening renders the report view
# --------------------------------------------------------------------------- #

#: The dialog's colour of each report tone (Dash's palette): red only for
#: the alarm tone (DASH-68).
TONE = {"alarm": "danger", "warning": "warning", "neutral": "secondary"}
_ROUTES = {"pathogen-view-report": "alerts",
           "organism-view-report": "organisms"}
_GENERATED = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


def _click(app, ident, config, sample):
    """The 17 outputs of ``handle_view_report`` for a click on ``ident``."""
    fn = get_callback_fn(app, "pathogen-report-modal",
                         input_contains="pathogen-view-report")
    click = MagicMock(triggered_id=ident, triggered=[{"value": 1}])
    alert = ident["type"] == "pathogen-view-report"
    with patch.object(dash_mod, "ctx", click):
        out = fn([1] if alert else [], [] if alert else [1], None, None,
                 False, {}, config, sample)
    assert len(out) == 17
    return out


def _api_report(config, route, key, sample, status=200):
    client, _hub = _build(**config)
    params = ({} if sample in (None, "All Samples")
              else {"sample": sample})
    r = client.get(f"/api/v1/{route}/{key}/report", params=params or None)
    assert r.status_code == status, r.text
    return r.json()["report"] if status == 200 else r.json()["detail"]


def _api_texts(r):
    """What the dialog must show for the API's report, as ``_dash_texts``
    reads a Dash dialog."""
    meta = {"Report generated": r["generated_at_text"]}
    if r["taxid_validation_label"] is not None:
        meta["Name check"] = r["taxid_validation_label"]
    if r["detected_in_text"] is not None:
        meta["Detected in"] = r["detected_in_text"]
        meta["Across samples"] = r["across_samples_text"]
    if r["lineage_text"] is not None:
        meta["Lineage"] = r["lineage_text"]
    elif r["gtdb_lineage_text"] is not None:
        meta["GTDB lineage"] = r["gtdb_lineage_text"]
    if r["state"] == "error":
        meta = {}
    colour = TONE[r["tone"]]
    banner = (f"{r['threat_label']} {r['threat_meaning']}"
              if r["threat_meaning"] else r["threat_label"])
    return {
        "name": r["name"], "common_name": r["common_name"],
        "annotation": r["annotation"], "category": r["category"],
        "bsl": r["bsl"],
        "reads": "N/A" if r["reads"] is None else f"{r['reads']:,}",
        "abundance": r["abundance_text"],
        "read_support": r["read_support_label"],
        "taxid": ("N/A" if r["shown_taxid"] is None
                  else str(r["shown_taxid"])),
        "action": r["action"], "action_level": colour,
        "notes": " ".join(r["notes"]),
        "references": [(x["label"], x["url"]) for x in r["references"]],
        "banner": banner,
        "banner_class": f"alert alert-{colour} text-center py-2"
                        + (" mb-0" if r["state"] == "pathogen" else ""),
        "meta": meta,
    }


def _same_minute(texts):
    """The generated time is the moment each report was built; both are
    checked for their form and compared without it."""
    meta = dict(texts["meta"])
    if "Report generated" in meta:
        assert _GENERATED.fullmatch(meta.pop("Report generated"))
    return {**texts, "meta": meta}


@pytest.mark.parametrize("case", sorted(ORACLE_CASES))
def test_the_dialog_states_what_the_api_states(app, tree, case):
    from tests.test_viewmodels_pathogen_report import _config as report_config
    taxid, sample, source, _watched = ORACLE_CASES[case]
    config = report_config(tree)
    out = _click(app, {"type": source, "taxid": taxid}, config, sample)
    report = _api_report(config, _ROUTES[source], taxid, sample)
    assert _same_minute(_dash_texts(out)) == _same_minute(_api_texts(report))
    # One rule for the stored taxid: the Taxonomy ID the dialog states.
    assert out[16] == {"taxid": report["shown_taxid"], "name": report["name"],
                       "threat_level": report["threat_level"]}


def test_red_only_for_the_alarm_tone(app, tree):
    """Correction (DASH-68): the dialog's banner and action take the view's
    tone; Dash coloured them by the threat level."""
    from tests.test_viewmodels_pathogen_report import _config as report_config
    config = report_config(tree)
    seen = {}
    for case, (taxid, sample, source, _w) in sorted(ORACLE_CASES.items()):
        out = _click(app, {"type": source, "taxid": taxid}, config, sample)
        tone = _api_report(config, _ROUTES[source], taxid, sample)["tone"]
        seen[case] = (tone, out[11])
        assert out[11] == TONE[tone]
        assert ("alert-danger" in out[14].className) == (tone == "alarm")
    assert {t for t, _c in seen.values()} == {"alarm", "warning", "neutral"}


def _panel_ids(results, config):
    """{card name: the View Report id its Dash card renders}."""
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from nanometa_live.app.tabs.dashboard_tab import _dash_alert_panel
    panel = _dash_alert_panel(str(results), None, config)
    rendered, _style = render_alert_panel(panel)
    from tests.test_reports_helpers import _walk
    ids = {}
    buttons = [n for n in _walk(rendered)
               if isinstance(getattr(n, "id", None), dict)
               and n.id.get("type") == "pathogen-view-report"]
    assert len(buttons) == len(panel.cards)
    for card, button in zip(panel.cards, buttons):
        ids[card.name] = button.id
    return ids


@pytest.mark.parametrize("profile", ["gtdb", "ncbi"])
def test_each_fork_alert_card_opens_its_own_report(app, world, monkeypatch,
                                                   profile):
    """E. coli and E. coli_F share NCBI 562. Each alert card carries its own
    report taxid, so its View Report opens its own entry's report, as the
    API's alert route states; keyed on 562 both opened E. coli's."""
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    from tests.test_watched_card_details import FORK_ENTRIES, FORKS
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES, "forks": FORKS})
    results = world("forks", profile)
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(FORK_ENTRIES))
    config = W._config(results)
    ids = _panel_ids(results, config)
    seen = {}
    for name, ident in ids.items():
        out = _click(app, ident, config, "barcode01")
        report = _api_report(config, "alerts", ident["taxid"], "barcode01")
        assert _same_minute(_dash_texts(out)) == _same_minute(
            _api_texts(report))
        seen[name] = (out[1], out[6])
    assert seen == {"Escherichia coli": ("Escherichia coli", "100"),
                    "Escherichia coli_F": ("Escherichia coli_F", "11")}
    assert len({i["taxid"] for i in ids.values()}) == 2


@pytest.mark.parametrize("source, key", [
    ("pathogen-view-report", 999999), ("organism-view-report", 999999),
    ("organism-view-report", "entry:999999")])
def test_a_number_no_longer_shown_states_the_apis_sentence(app, tree, source,
                                                           key):
    """A click whose card the current view no longer shows opens the
    dialog with the sentence the API answers its 404 with (DASH-67)."""
    from tests.test_viewmodels_pathogen_report import _config as report_config
    config = report_config(tree)
    out = _click(app, {"type": source, "taxid": key}, config, None)
    watched = isinstance(key, str)
    route = "watched" if watched else _ROUTES[source]
    sentence = _api_report(config, route, 999999, None, status=404)
    assert out[0] is True
    assert sentence in out[12]
    assert out[9] == ("N/A" if watched else "999999")
    assert out[16]["taxid"] == (None if watched else 999999)


def test_a_failed_watched_report_states_no_taxid(app, world, more_trees,
                                                 monkeypatch):
    """The error dialog of a watched card names the entry and states no
    Taxonomy ID: its number is the manager's key, not a taxid."""
    from nanometa_live.viewmodels import pathogen_report
    from tests.test_watched_card_details import _details_ids
    from tests.test_watched_card_controls import _view
    import tests.test_organisms_watched_matches_verdict as W
    results = world("graft_coll", "gtdb")
    ident = _details_ids(_view(results))["Bacillus anthracis"]
    monkeypatch.setattr(pathogen_report, "_build_report",
                        lambda *a, **k: (_ for _ in ()).throw(
                            RuntimeError("boom")))
    out = _click(app, ident, W._config(results), "barcode01")
    key = int(ident["taxid"].split(":")[1])
    assert (out[1], out[9]) == (f"Watched entry {key}", "N/A")
    assert out[16]["taxid"] is None
    assert "could not be built: boom" in out[12]


def test_the_dialog_renders_the_report_view():
    source = inspect.getsource(dash_mod)
    body = _body("handle_view_report")
    assert "build_report_payload(" not in body
    assert "_report_outputs(" in body
    helper = source.split("def _report_outputs(")[1].split("\ndef ")[0]
    assert "gather_pathogen_report(" in helper
    assert "report_dialog_outputs(" in helper


# --------------------------------------------------------------------------- #
# Acknowledge and Dismiss name the card's own entry
# --------------------------------------------------------------------------- #

#: Three fork entries on NCBI 562, each on its own database node, detected.
THREE_FORKS = [(4000549, "Escherichia coli", 100),
               (4000558, "Escherichia coli_E", 40),
               (4000553, "Escherichia coli_F", 11)]


def _fork_world(world, monkeypatch, profile, level):
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    from tests.test_watched_card_details import FORK_ENTRIES
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES,
                                              "forks3": THREE_FORKS})
    results = world("forks3", profile)
    entries = [dict(e, threat_level=level) for e in FORK_ENTRIES]
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(entries))
    return results, W._config(results)


def _rendered_panel(results, config):
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from nanometa_live.app.tabs.dashboard_tab import _dash_alert_panel
    from tests.test_reports_helpers import _walk
    panel = _dash_alert_panel(str(results), None, config)
    rendered, _style = render_alert_panel(panel)
    ids = [n.id for n in _walk(rendered)
           if isinstance(getattr(n, "id", None), dict)]
    return panel, ids


def _press_with(app, output_type, ident, config):
    """The notification an Acknowledge or Dismiss click on ``ident`` gives."""
    fn = get_callback_fn(app, "notification-trigger",
                         input_contains=output_type)
    click = MagicMock(triggered_id=ident, triggered=[{"value": 1}])
    with patch.object(dash_mod, "ctx", click):
        return fn([1], config)


@pytest.mark.parametrize("profile", ["gtdb", "ncbi"])
@pytest.mark.parametrize("level, control", [
    ("critical", "pathogen-acknowledge"), ("high", "pathogen-dismiss")])
def test_each_fork_card_acknowledges_and_dismisses_its_own_entry(
        app, world, monkeypatch, profile, level, control):
    """With the three E. coli fork cards shown, Acknowledge (critical) or
    Dismiss (high) on E. coli_F names E. coli_F and leaves E. coli and
    E. coli_E as they were. Keyed on the NCBI taxid 562 the three cards
    shared their ids, and the record named whatever 562 resolved to."""
    results, config = _fork_world(world, monkeypatch, profile, level)
    panel, ids = _rendered_panel(results, config)
    assert sorted(c.name for c in panel.cards) == [
        "Escherichia coli", "Escherichia coli_E", "Escherichia coli_F"]
    assert len({(i["type"], str(i["taxid"])) for i in ids}) == len(ids)
    by_card = {c.name: {"type": control, "taxid": c.report_key}
               for c in panel.cards}
    assert all(i in ids for i in by_card.values())
    out = _press_with(app, control, by_card["Escherichia coli_F"], config)
    assert "Escherichia coli_F" in out["message"]
    for other in ("Escherichia coli ", "Escherichia coli_E"):
        assert other not in out["message"] + " "
    panel_after, ids_after = _rendered_panel(results, config)
    assert ids_after == ids
    assert [(c.name, c.reads) for c in panel_after.cards] == [
        (c.name, c.reads) for c in panel.cards]


def test_a_config_with_only_the_override_resolves_the_dialogs_folder(app,
                                                                     tree):
    """Moved from tests/test_report_modal_taxid_resolution.py: a config
    that has not been through Start carries only results_dir_override, and
    the dialog reads that folder."""
    from tests.test_viewmodels_pathogen_report import _config as report_config
    full = report_config(tree)
    override = {k: v for k, v in full.items()
                if k != "results_output_directory"}
    override["results_dir_override"] = str(tree)
    ident = {"type": "pathogen-view-report", "taxid": 263}
    assert _click(app, ident, override, None)[6] == _click(
        app, ident, full, None)[6] == "966"


@pytest.mark.parametrize("levels, colour", [
    ((), "secondary"), (("success",), "success"), (("info",), "info"),
    (("warning", "info"), "warning"),
    (("info", "critical", "warning"), "danger")])
def test_the_count_badge_takes_the_most_severe_levels_colour(levels, colour):
    """Moved from the removed _get_alerts_badge_color: the badge's colour is
    that of the most severe level among the notices."""
    from nanometa_live.app.tabs.dashboard_render import notices_badge_colour
    from nanometa_live.viewmodels.notices import Notice, _notice_list
    notices = _notice_list(tuple(
        Notice(kind="system", level=lv, icon="bi-x", message=f"m{i}",
               at=0.0, at_text="") for i, lv in enumerate(levels)))
    assert notices_badge_colour(notices) == colour


# --------------------------------------------------------------------------- #
# Fix round 1: a card is named by the key it was rendered with, never by a
# second identity (a GTDB node equal to another card's NCBI taxid)
# --------------------------------------------------------------------------- #

#: On a GTDB-style database Y. pestis (NCBI 632) is matched on node 263,
#: and F. tularensis (NCBI 263) on node 5000; node 1392 is no watched one.
COLLIDING = [(263, "Yersinia pestis", 50), (5000, "Francisella tularensis", 900),
             (1392, "Gtdbus otherus", 30)]
COLLIDING_ENTRIES = [
    {"taxid": 632, "db_taxid": 263, "name": "Yersinia pestis",
     "threat_level": "critical", "alert_threshold": 10, "enabled": True},
    {"taxid": 263, "db_taxid": 5000, "name": "Francisella tularensis",
     "threat_level": "critical", "alert_threshold": 10, "enabled": True}]


@pytest.fixture
def colliding(world, monkeypatch):
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES,
                                              "colliding": COLLIDING})
    results = world("colliding", "gtdb")
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(COLLIDING_ENTRIES))
    return results, W._config(results)


def _colliding_panel(results, config):
    from nanometa_live.app.tabs.dashboard_tab import _dash_alert_panel
    panel = _dash_alert_panel(str(results), None, config)
    return {c.name: c for c in panel.cards}, panel


def test_each_card_has_one_report_key_unique_across_the_panel(colliding):
    results, config = colliding
    cards, panel = _colliding_panel(results, config)
    keys = [c.report_key for c in panel.cards]
    assert None not in keys and len(set(keys)) == len(keys)
    # Y. pestis's node 263 is F. tularensis's NCBI taxid, so neither card
    # takes it; each takes a number only it lists (fix round 2).
    assert (cards["Yersinia pestis"].report_key,
            cards["Francisella tularensis"].report_key) == (632, 5000)


def test_the_view_opens_the_card_its_key_names(colliding):
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    results, config = colliding
    _cards, panel = _colliding_panel(results, config)

    def report(key):
        return gather_pathogen_report(
            config=config, main_dir=str(results), taxid=key,
            sample="barcode01", snapshot_alerts=panel, opened_from="alert")

    assert (report(632).name, report(632).reads) == ("Yersinia pestis", 50)
    assert (report(5000).name, report(5000).reads) == (
        "Francisella tularensis", 900)
    # A number no card carries opens nothing on this database, whatever
    # entry's NCBI taxid it equals (263 is F. tularensis's).
    assert report(263) is None
    assert report(1392) is None


def test_the_dash_controls_name_the_card_their_key_names(app, colliding):
    from tests.test_reports_helpers import _walk
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from nanometa_live.viewmodels.pathogen_report import NOT_SHOWN
    results, config = colliding
    _cards, panel = _colliding_panel(results, config)
    rendered, _style = render_alert_panel(panel)
    ids = [n.id for n in _walk(rendered)
           if isinstance(getattr(n, "id", None), dict)]
    yp = {"type": "pathogen-view-report", "taxid": 632}
    assert yp in ids and len({(i["type"], i["taxid"]) for i in ids}) == len(ids)
    out = _click(app, yp, config, "barcode01")
    assert (out[1], out[6]) == ("Yersinia pestis", "50")
    for control in ("pathogen-acknowledge",):
        notice = _press_with(app, control, {"type": control, "taxid": 632},
                             config)
        assert "Yersinia pestis" in notice["message"]
        assert "Francisella" not in notice["message"]
    unknown = _click(app, {"type": "pathogen-view-report", "taxid": 1392},
                     config, "barcode01")
    assert NOT_SHOWN["alert"].format(key=1392) in unknown[12]
    assert "anthracis" not in str(unknown)
    for control in ("pathogen-acknowledge", "pathogen-dismiss"):
        notice = _press_with(app, control, {"type": control, "taxid": 1392},
                             config)
        assert NOT_SHOWN["alert"].format(key=1392) in notice["message"]
        assert "anthracis" not in notice["message"]


def test_a_high_card_dismisses_the_card_its_key_names(app, colliding,
                                                      monkeypatch):
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    results, config = colliding
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager(
        [dict(e, threat_level="high") for e in COLLIDING_ENTRIES]))
    notice = _press_with(app, "pathogen-dismiss",
                         {"type": "pathogen-dismiss", "taxid": 632}, config)
    assert "Yersinia pestis" in notice["message"]
    assert "Francisella" not in notice["message"]


def test_the_api_opens_the_card_its_key_names(colliding):
    from nanometa_live.viewmodels.pathogen_report import NOT_SHOWN
    results, config = colliding
    report = _api_report(config, "alerts", 632, "barcode01")
    assert (report["name"], report["reads"]) == ("Yersinia pestis", 50)
    for stale in (263, 1392):
        assert _api_report(config, "alerts", stale, "barcode01",
                           status=404) == NOT_SHOWN["alert"].format(key=stale)
    client, _hub = _build(**config)
    cards = _get(client, "/alerts")["panel"]["cards"]
    assert {c["name"]: c["report_key"] for c in cards} == {
        "Yersinia pestis": 632, "Francisella tularensis": 5000}


def test_report_keys_are_unique_on_a_capped_panel(_isolated, monkeypatch,
                                                  tmp_path):
    """30 shown cards of 34 hits: every card has a report key, and no two
    share one."""
    from nanometa_live.app.tabs.dashboard_tab import _dash_alert_panel
    watched = scale_watchlist(34)
    results = write_results_tree(tmp_path / "t", ["barcode01", "barcode02"],
                                 60, 8, 3, watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    panel = _dash_alert_panel(str(results), None,
                              {"results_output_directory": str(results),
                               "min_reads_for_validation": 10})
    keys = [c.report_key for c in panel.cards]
    assert len(keys) == 30 and None not in keys
    assert len(set(keys)) == len(keys)



# --------------------------------------------------------------------------- #
# Fix round 2: a stale number opens no entry on a non-NCBI database, and a
# card's key does not depend on the order of the cards
# --------------------------------------------------------------------------- #

def _without_yersinia(panel):
    from dataclasses import replace
    return replace(panel, cards=tuple(c for c in panel.cards
                                      if c.name != "Yersinia pestis"))


@pytest.mark.parametrize("stale", [263, 632])
def test_a_stale_number_opens_no_entry_on_a_gtdb_database(app, colliding,
                                                           monkeypatch,
                                                           stale):
    """The Y. pestis card has left the panel (the cap, an entry disabled
    elsewhere, a folder switch). Its number, or the node it was matched on
    (263, F. tularensis's NCBI taxid), opens nothing in the view, the
    not-shown sentence in Dash and a 404 from the route."""
    from nanometa_live.app.tabs import dashboard_tab
    from nanometa_live.viewmodels.pathogen_report import (
        NOT_SHOWN, gather_pathogen_report)
    results, config = colliding
    _cards, panel = _colliding_panel(results, config)
    gone = _without_yersinia(panel)
    assert gather_pathogen_report(
        config=config, main_dir=str(results), taxid=stale,
        sample="barcode01", snapshot_alerts=gone,
        opened_from="alert") is None
    monkeypatch.setattr(dashboard_tab, "_dash_alert_panel",
                        lambda *_a, **_k: gone)
    out = _click(app, {"type": "pathogen-view-report", "taxid": stale},
                 config, "barcode01")
    assert NOT_SHOWN["alert"].format(key=stale) in out[12]
    assert "Francisella" not in str(out[1])


def test_a_stale_route_number_is_404_on_a_gtdb_database(colliding,
                                                        monkeypatch):
    from nanometa_live.viewmodels import alerts as av
    from nanometa_live.viewmodels.pathogen_report import NOT_SHOWN
    results, config = colliding
    real = av.gather_alert_panel

    def without(*args, **kwargs):
        return _without_yersinia(real(*args, **kwargs))

    monkeypatch.setattr("nanometa_live.api.hub.gather_alert_panel", without)
    assert _api_report(config, "alerts", 263, "barcode01",
                       status=404) == NOT_SHOWN["alert"].format(key=263)


def test_on_an_ncbi_database_a_number_still_opens_its_watched_entry(
        colliding, monkeypatch):
    """Where the profile says taxids are NCBI's, a number no card carries
    is a watched entry's NCBI taxid, as the alert route documents."""
    from nanometa_live.viewmodels import pathogen_report_opening as po
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    results, config = colliding
    _cards, panel = _colliding_panel(results, config)
    gone = _without_yersinia(panel)
    monkeypatch.setattr(po, "taxids_are_ncbi", lambda: True)
    report = gather_pathogen_report(
        config=config, main_dir=str(results), taxid=632, sample="barcode01",
        snapshot_alerts=gone, opened_from="alert")
    assert report is not None and report.name == "Yersinia pestis"


def _card_pair(order):
    from nanometa_live.viewmodels.alerts import AlertCard, _with_report_keys
    def card(name, taxid, node):
        return (AlertCard(tier="critical", name=name, common_name="",
                          taxid=taxid, reads=10, abundance_pct=1.0,
                          confidence="LOW", recommendation=None, samples=(),
                          attribution_taxid=None, validation=None,
                          ambiguous_with=()),
                {"name": name, "taxid": taxid, "detected_taxid": node})
    pairs = {"yp": card("Yersinia pestis", 632, 263),
             "ft": card("Francisella tularensis", 263, 5000)}
    chosen = [pairs[k] for k in order]
    out = _with_report_keys([c for c, _d in chosen], [d for _c, d in chosen])
    return {c.name: c.report_key for c in out}


def test_a_cards_key_does_not_depend_on_the_order_of_the_cards():
    """[Yp, Ft] gave Yp 263 and [Ft, Yp] gave Ft 263: a re-sort as reads
    grow moved a number to another card."""
    assert _card_pair(["yp", "ft"]) == _card_pair(["ft", "yp"]) == {
        "Yersinia pestis": 632, "Francisella tularensis": 5000}


def test_a_card_whose_numbers_another_card_lists_has_no_control(app):
    """Two cards that each list the other's numbers (node 263 and NCBI 632,
    node 632 and NCBI 263) get no key, and no View Report, Acknowledge or
    Dismiss is drawn for them."""
    from dataclasses import replace
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from nanometa_live.viewmodels.alerts import (
        EMPTY_ALERT_PANEL, AlertCard, _with_report_keys)
    from tests.test_reports_helpers import _walk

    def card(name, taxid, tier):
        return AlertCard(tier=tier, name=name, common_name="", taxid=taxid,
                         reads=10, abundance_pct=1.0, confidence="LOW",
                         recommendation="act", samples=(),
                         attribution_taxid=None, validation=None,
                         ambiguous_with=())

    for tier in ("critical", "high", "watched"):
        cards = _with_report_keys(
            [card("A", 632, tier), card("B", 263, tier)],
            [{"taxid": 632, "detected_taxid": 263},
             {"taxid": 263, "detected_taxid": 632}])
        assert [c.report_key for c in cards] == [None, None]
        rendered, _style = render_alert_panel(replace(
            EMPTY_ALERT_PANEL, cards=tuple(cards), critical_count=2))
        controls = [n.id for n in _walk(rendered)
                    if isinstance(getattr(n, "id", None), dict)
                    and n.id.get("type") in ("pathogen-view-report",
                                             "pathogen-acknowledge",
                                             "pathogen-dismiss")]
        assert controls == [], tier
