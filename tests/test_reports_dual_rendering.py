"""The Dash Reports tab is rendered from the Reports view.

``render_reports_content`` gathers one ``ReportsView`` (``gather_reports``)
and renders it; the HTTP API serialises the same view at ``GET /reports``.
Each card the Dash tab shows must therefore state, in Dash's reading order,
what the API's JSON states for the same results folder, and the callback may
load nothing itself.

Rendering from the view brings the recorded corrections into the Dash tab
(checklist REP-16, REP-35 to REP-39): a produced assembly made with the
low-depth override says so, a failed assembly keeps the targets the pipeline
declined, the alerts not listed and the entries that could not be read are
counted, an unrecognised decision record is stated, the chart numbers its
batches from the session and states the batches it covers, and per target
only the latest attempt's decline is listed. The decline bar's colour follows
the view's ``depth_tone``.
"""

import inspect
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from nanometa_live.app.tabs import reports_helpers, reports_tab
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_reports_helpers import _all_text, _walk
from tests.test_viewmodels_reports import (  # noqa: F401
    _backdate, _decision, _marker, _ordered, _realtime, _stats, _taxpasta,
    _write_json, loaders,
)

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _api(config):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    session = ConfigService(dict(config), backend=backend)
    hub = StateHub(backend, session)
    body = TestClient(create_api(backend, session, hub)).get(
        "/api/v1/reports").json()
    assert body["error"] is None, body
    return body["view"]


def _dash(monkeypatch, config):
    app = make_callback_app(reports_tab.register_reports_callbacks)
    fn = get_callback_fn(app, "reports-content")
    monkeypatch.setattr(reports_tab, "ctx", MagicMock(triggered_id="tabs"))
    return fn("reports-tab", "fp", 0, config)[0]


def _t(*texts):
    return [t.strip() for t in texts if t and t.strip()]


# What the Dash tab must show, in its reading order, from the API's JSON.

def _performance(p):
    if p is None:
        return []
    out = ["Live Performance", "(realtime run)"]
    for k in p["kpis"]:
        out += _t(k["text"], k["label"])
    out += _t(" ".join(_t(p["batch_reads_window"], p["batch_reads_note"])))
    if p["alerts"] or p["alerts_hidden_note"]:
        out.append("Alerts")
        for a in p["alerts"]:
            out += _t(a["level_label"], a["message"])
        out += _t(p["alerts_hidden_note"])
    return out


def _taxpasta_texts(t):
    if t is None:
        return []
    out = ["Standardized abundance (taxpasta)", f"- {t['summary']}", "Taxon",
           "Total", *t["samples"]]
    for r in t["taxa"]:
        out += [r["name"], f"{r['total']:,}", *(f"{c:,}" for c in r["counts"])]
    return out


def _declined(rows):
    out = []
    for d in rows:
        out += _t(d["target"], d["reason_label"], d["detail"])
    return out


def _block(b):
    out = _t(b["target"])
    for k in b["kpis"]:
        out += _t(k["text"], k["label"])
    out += _t(b["depth_note"], b["override_note"])
    if not b["contigs"]:
        return out + [b["contigs_note"]]
    out += ["Contig", "Length", "Depth", "Circular"]
    for c in b["contigs"]:
        out += _t(c["name"], f"{c['length']:,}", c["depth_text"],
                  "yes" if c["circular"] else "no")
    return out


def _unrecognised(a):
    if not a["unrecognised"]:
        return []
    return [a["unrecognised_title"]] + [u["text"] for u in a["unrecognised"]]


def _assembly(a):
    out = ["Assembly"]
    if a["state"] == "produced":
        for b in a["assemblies"]:
            out += _block(b)
        if a["declined"]:
            out += [a["declined_title"]] + _declined(a["declined"])
        if a["failed_tasks"]:
            out += [a["failed_title"], a["failed_message"]]
    else:
        out += _t(a["title"], a["message"])
        if a["declined"]:
            out += _t(a["declined_title"], a["declined_message"])
            out += _declined(a["declined"])
    return out + _unrecognised(a)


def _reports(view):
    out = ["Pipeline Reports"]
    for r in view["pipeline_reports"]:
        out += [r["label"], r["description"],
                "Open" if r["produced"] else r["label_not_produced"]]
    return out + _t(view["pipeline_reports_note"])


#: The decline bar's colour of each depth tone (Dash's palette).
BAR = {"caution": "warning", "neutral": "success"}


def _of_class(node, name):
    return [n for n in _walk(node) if n.__class__.__name__ == name]


def _assert_same(monkeypatch, root, config):
    config = {**config, "results_output_directory": str(root)}
    view = _api(config)
    dash = _dash(monkeypatch, config)
    perf, taxpasta, assembly, reports, multiqc = dash.children
    assert _ordered(perf) == _performance(view["performance"])
    assert _ordered(taxpasta) == _taxpasta_texts(view["taxpasta"])
    assert _ordered(assembly) == _assembly(view["assembly"])
    assert _ordered(reports) == _reports(view)
    assert _ordered(multiqc) == (["MultiQC (embedded)"]
                                 if view["multiqc_key"] else [])
    bars = [(b.value, b.color) for b in _of_class(assembly, "Progress")]
    assert bars == [(d["depth_percent"], BAR[d["depth_tone"]])
                    for d in view["assembly"]["declined"]
                    if d["depth_percent"] is not None]
    frames = [f.src.split("?")[0] for f in _of_class(multiqc, "Iframe")]
    assert frames == ([f"/reports/{view['multiqc_key']}"]
                      if view["multiqc_key"] else [])
    return view, dash


# --------------------------------------------------------------------------- #
# Trees
# --------------------------------------------------------------------------- #

def _attempts(root, sample, taxid, attempts, **kw):
    for n in attempts:
        _decision(root, sample, taxid=taxid, attempt=n, suffix=f".attempt{n}",
                  estimated_depth=n / 100, required_depth=30.0, **kw)


def _full(root):
    """A real-time run with every correction at once."""
    alerts = [{"level": ("warning", "error", "info")[i % 3],
               "message": f"Alert {i}"} for i in range(30)] + ["x", 7]
    _realtime(root, batch_reads=(120, None, 290), alerts=alerts)
    stats = root / "realtime_stats" / "cumulative_stats.json"
    import json
    data = json.loads(stats.read_text())
    data["session_info"]["total_batches"] = 250
    stats.write_text(json.dumps(data))
    _taxpasta(root)
    # A produced assembly made with the override, declined at attempt 1.
    _stats(root, "barcode05", coverage=6.0, taxid=263)
    _attempts(root, "barcode05", 263, [1])
    _decision(root, "barcode05", taxid=263, decision="attempt",
              reason="low_depth_override", attempt=2, suffix=".attempt2",
              reason_text="Assembled at 0.2x because low-depth assembly was "
                          "allowed: fragments, not a genome.")
    # Another target declined three times (the latest is listed), one at
    # the depth needed, and an unrecognised record.
    _attempts(root, "barcode06", 4007169, [1, 2, 9])
    _decision(root, "barcode07", taxid=None, estimated_depth=40.0,
              required_depth=30.0)
    _decision(root, "barcode08", decision="maybe", reason="too_cold",
              reason_text="Text the pipeline wrote.")
    _marker(root, "FLYE", "barcode09")
    (root / "multiqc").mkdir()
    (root / "multiqc" / "multiqc_report.html").write_text("<html></html>")
    _backdate(root)


def _failed_with_declines(root):
    _marker(root, "FLYE", "barcode09")
    _attempts(root, "barcode06", 4007169, [1, 2])
    _backdate(root)


def _declined_only(root):
    _decision(root, "barcode06", reason="no_reads", taxid=None)
    _decision(root, "barcode07", estimated_depth=3.0, required_depth=30.0)
    _backdate(root)


CASES = {
    "full": (_full, {"enable_assembly": True}),
    "failed_with_declines": (_failed_with_declines, {"enable_assembly": True}),
    "declined": (_declined_only, {"enable_assembly": True}),
    "off": (_backdate, {"enable_assembly": False}),
    "awaiting": (_backdate, {"enable_assembly": True}),
    "unknown": (_backdate, {}),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_tab_shows_what_the_api_states(monkeypatch, tmp_path, loaders,
                                           case):
    build, config = CASES[case]
    build(tmp_path)
    _assert_same(monkeypatch, tmp_path, config)


def test_the_corrections_reach_the_dash_tab(monkeypatch, tmp_path, loaders):
    _full(tmp_path)
    view, dash = _assert_same(monkeypatch, tmp_path,
                              {"enable_assembly": True})
    text = _all_text(dash)
    perf, assembly = view["performance"], view["assembly"]
    # REP-36: the alerts past 25 and the entries that are no alerts.
    assert perf["alerts_hidden"] == 5 and perf["alerts_unreadable"] == 2
    assert perf["alerts_hidden_note"] in text
    # REP-38: the chart numbers its batches from the session.
    assert perf["batch_reads_window"] == "Batches 248 to 250 of 250"
    (graph,) = _of_class(dash.children[0], "Graph")
    assert list(graph.figure.data[0].x) == [248, 249, 250]
    assert list(graph.figure.data[0].y) == [120, None, 290]
    # REP-16: the produced block made with the override says fragments.
    (block,) = assembly["assemblies"]
    assert block["low_depth_override"] and block["override_note"] in text
    # REP-39: a produced target lists no decline, another its latest.
    assert [d["target"] for d in assembly["declined"]] == [
        "barcode06, taxid 4007169", "barcode07"]
    # REP-37: the unrecognised record is stated.
    assert assembly["unrecognised"][0]["text"] in text


def test_a_failed_assembly_keeps_its_declines_in_dash(monkeypatch, tmp_path,
                                                      loaders):
    """REP-35: the failed card states the declined targets too."""
    _failed_with_declines(tmp_path)
    view, dash = _assert_same(monkeypatch, tmp_path,
                              {"enable_assembly": True})
    assert view["assembly"]["state"] == "failed"
    assert "barcode06, taxid 4007169" in _all_text(dash)


def test_the_bar_colour_is_the_views_depth_tone(monkeypatch, tmp_path,
                                                loaders):
    """REP-12: the view decides the tone; Dash draws a caution amber and
    the depth needed in its own green, as before."""
    _declined_only(tmp_path)
    _decision(tmp_path, "barcode08", taxid=None, estimated_depth=31.0,
              required_depth=30.0)
    _backdate(tmp_path)
    view, dash = _assert_same(monkeypatch, tmp_path,
                              {"enable_assembly": True})
    tones = [d["depth_tone"] for d in view["assembly"]["declined"]
             if d["depth_percent"] is not None]
    assert tones == ["caution", "neutral"]
    source = inspect.getsource(reports_helpers)
    assert "< 100" not in source and "<100" not in source


# --------------------------------------------------------------------------- #
# The callback renders the view and loads nothing itself
# --------------------------------------------------------------------------- #

LOADERS = ("detect_reports(", "load_realtime_stats(", "load_assembly_stats(",
           "load_assembly_decisions(", "load_taxpasta_long(",
           "load_taxpasta_table(", "assembly_failed_tasks(",
           "name_by_taxid(", "load_kraken_data(")


def test_render_reports_content_renders_the_view_and_loads_nothing():
    source = inspect.getsource(reports_tab.register_reports_callbacks)
    body = source.split("def render_reports_content(")[1]
    assert "gather_reports(" in body
    for loader in LOADERS:
        assert loader not in body, loader
    module = inspect.getsource(reports_tab)
    for name in ("load_taxpasta_long", "load_realtime_stats",
                 "load_assembly_stats", "detect_reports"):
        assert name not in module, name


def test_the_builders_hold_no_copy_of_the_views_rules():
    """The pivot, the tile lists and the assembly precedence are the view's
    (taxpasta_view, performance_view, assembly_view_of); the Dash builders
    render what those return."""
    source = inspect.getsource(reports_helpers)
    for rule in ("sorted(totals", "by_taxid.setdefault(", "format_quantity(",
                 "assembly_coverage(", "declined_target(",
                 "failed_alone_message(", 'd.get("decision")'):
        assert rule not in source, rule
