"""The Dash Quality Control tab is rendered from the QC view models.

Each QC callback gathers one view (``gather_qc``, ``gather_qc_table``,
``gather_qc_charts``) and renders it (``app/tabs/qc_render.py``,
``build_qc_figures``); the HTTP API serialises the same views. The stage
strip, the guidance banner, the two cards, the "After filtering" heading,
the ten technical lines, the Sample Breakdown rows and the four processing
charts that the Dash tab shows must therefore state what the API states for
the same results folder, sample and status.

Dash keeps its own colours for each level (the React colour corrections do
not reach it); a level is compared by the colour Dash gives it.
"""

import inspect
import itertools
import sys
import time
from contextlib import ExitStack, contextmanager
from unittest.mock import MagicMock, patch

import dash_bootstrap_components as dbc
import pytest
from dash import dcc, html
from fastapi.testclient import TestClient

from nanometa_live.app.tabs import qc_tab
from nanometa_live.app.utils.debounce import fp_to_store
from nanometa_live.viewmodels import qc_charts as qc_charts_vm
from tests import qc_trees
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_reports_helpers import _all_text, _walk

pytestmark = pytest.mark.unit

#: A finished run of this process whose inbox holds twelve read files
#: (``files_waiting`` counts sample folders too; C4).
STATUS = {"running": False, "completed": True, "pipeline_status": "completed",
          "files_waiting": 12}
SAMPLES = ("All Samples", "barcode01", "barcode02")

#: The colour Dash gives each level, by the surface that shows it.
_DELTA_LEVELS = {"stage-strip-delta--green": "good",
                 "stage-strip-delta--amber": "fair",
                 "stage-strip-delta--red": "poor",
                 "stage-strip-delta--muted": "not_measured"}
_BAND_LEVELS = {"#28a745": "good", "#ffc107": "fair", "#dc3545": "poor",
                "#6c757d": "not_measured"}
_ACCENT_LEVELS = {"#155724": "good", "#664d03": "fair", "#721c24": "poor",
                  "#6c757d": "not_measured"}
_GUIDANCE_TONES = {"bi-check-circle-fill": "good",
                   "bi-exclamation-octagon-fill": "action",
                   "bi-exclamation-triangle-fill": "review"}


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

class Backend:
    def __init__(self, status):
        self.status, self.config = dict(status), None

    def get_status(self):
        return dict(self.status)


def _clear():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import classification_loaders, loader_utils
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(loader_utils, "CACHE_MAX_ENTRIES",
                        loader_utils.CACHE_MAX_ENTRIES)
    monkeypatch.setattr(classification_loaders, "_REPORT_FRAME_CACHE_MAX",
                        classification_loaders._REPORT_FRAME_CACHE_MAX)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    _clear()
    yield
    _clear()


@pytest.fixture(scope="module")
def app():
    return make_callback_app(qc_tab.register_qc_callbacks)


class Pair:
    """One results folder seen through the API and through Dash."""

    def __init__(self, results, status=STATUS, **config):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService
        self.results = results
        backend = Backend(status)
        session = ConfigService(dict(
            config, results_output_directory=str(results)), backend=backend)
        self.hub = StateHub(backend, session)
        self.client = TestClient(create_api(backend, session, self.hub))
        self.status = backend.get_status()
        self.config = session.effective_config(self.status)

    def api(self, path):
        response = self.client.get(f"/api/v1{path}")
        assert response.status_code == 200, (path, response.text)
        return response

    def view(self, sample):
        path = "/qc" if sample == "All Samples" else f"/samples/{sample}/qc"
        body = self.api(path).json()
        return body["view"]

    def fingerprint(self):
        snap = self.hub.snapshot()
        return {"fp": f"fp-{next(_calls)}", "ts": snap.data_changed_at}


_calls = itertools.count()


def _pair(tmp_path, name, **kw):
    return Pair(qc_trees.build_tree(tmp_path / name / "results", name), **kw)


@contextmanager
def _fired_by_the_fingerprint():
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    with patch.object(qc_tab, "ctx", fake):
        yield


#: The callbacks that also write the Store of what they drew in the tab
#: (``qc_tab._rendered``); ``_dash`` returns what they draw.
_RECORDING = {
    "cumul-reads-graph", "qc-charts-caption", "per-sample-table",
    "base-quality-card-container", "read-statistics-card-container",
    "qc-after-filtering-source", "qc-stage-strip",
    "qc-action-guidance-container"}


def _dash(app, output_id, *args):
    with _fired_by_the_fingerprint():
        out = get_callback_fn(app, output_id)(*args)
    if output_id not in _RECORDING:
        return out
    assert out[-1] == fp_to_store(args[0])
    drawn = list(out[:-1])
    return drawn[0] if len(drawn) == 1 else drawn


# --------------------------------------------------------------------------- #
# What Dash shows, read back from its components
# --------------------------------------------------------------------------- #

def _class(node, name):
    return name in (getattr(node, "className", None) or "").split()


def _first(component, name):
    return next((n for n in _walk(component) if _class(n, name)), None)


def _texts(node):
    """The strings under ``node`` in screen order, joined as shown."""
    parts = []
    for n in _walk(node):
        children = getattr(n, "children", None)
        if isinstance(children, str):
            parts.append(children)
        elif isinstance(children, (list, tuple)):
            parts.extend(c for c in children if isinstance(c, str))
    return "".join(parts).strip()


def dash_strip(component):
    """(slots, filter delta, rate text, rate level, time line) of the strip;
    None for its placeholder."""
    slots_div = _first(component, "stage-strip-slots")
    if slots_div is None:
        assert "Waiting for data..." in _all_text(component)
        return None
    raw, arrow1, filtered, arrow2, classified = slots_div.children

    def slot(div):
        note = _first(div, "stage-strip-unavailable-note")
        return (_first(div, "stage-strip-slot-heading").children,
                _first(div, "stage-strip-count").children,
                note.children if note is not None else None,
                _first(div, "stage-strip-subtitle").children)

    def delta(arrow):
        div = arrow.children[1]
        level = next(lvl for cls, lvl in _DELTA_LEVELS.items()
                     if _class(div, cls))
        return div.children, level

    stamp = _first(component, "stage-strip-timestamp")
    return {"raw": slot(raw), "filtered": slot(filtered),
            "classified": slot(classified),
            "filter_delta": delta(arrow1)[0], "rate": delta(arrow2),
            "time": stamp.children if stamp is not None else None}


def api_strip(view):
    stage = view["stage"]
    if stage is None:
        return None

    def slot(s):
        return (s["heading"], s["count_text"], s["note"], s["subtitle"])
    at = stage["data_changed_at"]
    return {"raw": slot(stage["raw"]), "filtered": slot(stage["filtered"]),
            "classified": slot(stage["classified"]),
            "filter_delta": stage["filter_delta_text"],
            "rate": (stage["classification_rate"]["text"],
                     stage["classification_rate"]["level"]),
            "time": None if at is None else
            f"Last updated {time.strftime('%H:%M:%S', time.localtime(at))}"}


def dash_guidance(component):
    if component == "":
        return ("none", None, (), None)
    icon, strong, body = component.children
    token = next(t for t in icon.className.split() if t.startswith("bi-"))
    if isinstance(body, html.Ul):
        return (_GUIDANCE_TONES[token], strong.children,
                tuple(li.children for li in body.children), None)
    return (_GUIDANCE_TONES[token], strong.children, (), body.children)


def api_guidance(view):
    g = view["guidance"]
    return (g["tone"], g["lead"], tuple(g["items"]), g["body"])


def _metric(card, name):
    column = _first(card, f"qc-metric-{name}")
    value = _first(column, "qc-metric-value")
    label = _first(column, "qc-metric-label")
    return column, value, label


def _band(card, name):
    _column, value, label = _metric(card, name)
    colour = (value.style or {}).get("color")
    return (_texts(value), _BAND_LEVELS[colour], label.children)


def _read_set(output, card):
    caption = _first(output, "qc-read-set-caption")
    if caption is None:
        return None
    mismatch = _first(output, "qc-read-set-mismatch")
    return (caption.children, mismatch.children if mismatch else None)


def dash_base_card(output):
    card = _first(output, "base-quality-card")
    if card is None:
        return None
    curve = next((n.figure.data[0].y for n in _walk(card)
                  if isinstance(n, dcc.Graph)), ())
    note = _first(card, "qc-curve-note")
    _c, bases, detail = _metric(card, "bases")
    return {"source": None,
            "q20": _band(card, "q20"), "q30": _band(card, "q30"),
            "accent": _ACCENT_LEVELS[card.style["borderLeft"].split()[-1]],
            "bases": (_texts(bases), detail.children),
            "curve": [round(v, 6) for v in curve],
            "curve_note": note.children if note is not None else None,
            "read_set": _read_set(output, card)}


def api_base_card(view):
    card = view["base_quality"]
    if card is None:
        return None
    band = lambda b: (b["text"], b["level"], b["label"])  # noqa: E731
    note = card["read_set"]
    return {"source": None, "q20": band(card["q20"]), "q30": band(card["q30"]),
            "accent": card["accent"],
            "bases": (card["total_bases_text"], card["total_bases_detail"]),
            "curve": [round(v, 6) for v in card["curve"]],
            "curve_note": card["curve_note"],
            "read_set": None if note is None else (note["caption"],
                                                    note["mismatch"])}


def dash_read_card(output):
    card = _first(output, "read-statistics-card")
    if card is None:
        return None
    _c, mean, _label = _metric(card, "mean")
    detail = _first(card, "qc-metric-detail")
    change = _first(card, "qc-metric-change")
    return {"mean": _texts(mean),
            "detail": detail.children if detail is not None else None,
            "change": _texts(change) if change is not None else None,
            "n50": _band(card, "n50"), "gc": _band(card, "gc"),
            "read_set": _read_set(output, card)}


def api_read_card(view):
    card = view["read_statistics"]
    if card is None:
        return None
    band = lambda b: (b["text"], b["level"], b["label"])  # noqa: E731
    note = card["read_set"]
    change = card["length_change_text"]
    return {"mean": card["mean_length_text"],
            "detail": None if change else card["mean_length_detail"],
            "change": change,
            "n50": band(card["n50"]), "gc": band(card["gc"]),
            "read_set": None if note is None else (note["caption"],
                                                    note["mismatch"])}


def _empty_title(output):
    return next((n.children for n in _walk(output)
                 if isinstance(n, html.H5)), None)


# --------------------------------------------------------------------------- #
# The per-sample view
# --------------------------------------------------------------------------- #

def _dash_page(app, pair, sample):
    fp = pair.fingerprint()
    cfg, status = pair.config, pair.status
    due = _dash(app, "qc-stats-due", fp, sample, 0, None, {"n": 0}, cfg)
    return {
        "strip": _dash(app, "qc-stage-strip", fp, sample, 0, cfg, status),
        "guidance": _dash(app, "qc-action-guidance-container", fp, sample, 0,
                          cfg, status),
        "base": _dash(app, "base-quality-card-container", fp, sample, 0,
                      "qc-tab", cfg, status),
        "read": _dash(app, "read-statistics-card-container", fp, sample, 0,
                      "qc-tab", cfg, status),
        "heading": _dash(app, "qc-after-filtering-source", fp, sample, 0,
                         "qc-tab", cfg, status),
        "lines": list(_dash(app, "qc-reads-pre-filtering", due, fp, sample,
                            cfg, status, None)[:10]),
    }


TREES = ("fastp", "chopper", "seqkit_only", "kraken_only", "amplicon",
         "every_status")


@pytest.mark.parametrize("name", TREES)
def test_dash_states_what_the_api_states(isolated, tmp_path, app, name):
    config = {"chopper_minlength": 200} if name == "amplicon" else {}
    pair = _pair(tmp_path, name, **config)
    for sample in SAMPLES:
        view = pair.view(sample)
        page = _dash_page(app, pair, sample)
        assert dash_strip(page["strip"]) == api_strip(view), sample
        assert dash_guidance(page["guidance"]) == api_guidance(view), sample
        assert dash_base_card(page["base"]) == api_base_card(view), sample
        assert dash_read_card(page["read"]) == api_read_card(view), sample
        if view["base_quality"] is None:
            assert _empty_title(page["base"]) == "No Quality Data"
        if view["read_statistics"] is None:
            assert _empty_title(page["read"]) == "No Read Statistics"
        heading = view["after_filtering_heading"]
        assert page["heading"] == ("" if heading is None else f" {heading}")
        assert page["lines"] == [line["text"] for line in view["technical"]]


def test_the_corrections_reach_dash(isolated, tmp_path, app):
    """C2, C3, C4, C8, C11, C12 and C14 as Dash now shows them."""
    pair = _pair(tmp_path, "fastp")
    page = _dash_page(app, pair, "barcode01")
    strip = dash_strip(page["strip"])
    assert strip["filter_delta"] == "20.0% removed"        # C12, was 30.0%
    assert strip["raw"][3] == "(FASTP)"
    assert strip["time"].startswith("Last updated ")       # C8: the data time
    assert page["heading"] == " (fastp)"                    # C11, was SeqKit

    pair = _pair(tmp_path, "seqkit_only", qc_tool="filtlong")
    page = _dash_page(app, pair, "barcode01")
    strip = dash_strip(page["strip"])
    assert strip["raw"][3] == "(Filtlong)"                  # C14, was Chopper
    assert page["lines"][6] == "Classified reads: --"       # C3, was 0 (0%)
    assert strip["classified"][1] == "--"

    pair = _pair(tmp_path, "chopper")
    page = _dash_page(app, pair, "All Samples")
    assert page["lines"][0] == "Raw reads (before filtering): 1,150"  # C2
    assert "1,887" not in " ".join(page["lines"])          # the estimate
    assert page["lines"][8:] == ["Files processed: 5",
                                 "Files awaiting processing: 7"]  # C4


def test_the_strip_states_no_time_it_does_not_have(isolated, tmp_path, app):
    """Without a time in the fingerprint Store the strip states none (C8);
    it used to state the time of the render."""
    pair = _pair(tmp_path, "fastp")
    strip = _dash(app, "qc-stage-strip", {"fp": "no-time"}, "All Samples",
                  0, pair.config, pair.status)
    assert dash_strip(strip)["time"] is None
    assert "Last updated" not in _all_text(strip)


def test_without_results_dash_shows_the_empty_states(isolated, tmp_path, app):
    config = {"results_output_directory": str(tmp_path / "absent")}
    fp = {"fp": "absent", "ts": None}
    strip = _dash(app, "qc-stage-strip", fp, "All Samples", 0, config, {})
    assert dash_strip(strip) is None
    assert _dash(app, "qc-action-guidance-container", fp, "All Samples", 0,
                 config, {}) == ""
    base = _dash(app, "base-quality-card-container", fp, "All Samples", 0,
                 "qc-tab", config, {})
    assert _empty_title(base) == "No Quality Data"
    lines = _dash(app, "qc-reads-pre-filtering", {"n": 1}, fp, "All Samples",
                  config, {}, None)
    assert all(text.endswith(": --") for text in lines[:10])
    assert _dash(app, "per-sample-table", fp, "All Samples", 0, "qc-tab",
                 config, {}) == []


def test_a_failed_load_is_dashs_error(isolated, tmp_path, app):
    pair = _pair(tmp_path, "fastp")
    fp = pair.fingerprint()
    with patch("nanometa_live.viewmodels.qc_inputs.load_fastp_data",
               side_effect=OSError("disk gone")):
        base = _dash(app, "base-quality-card-container", fp, "barcode01", 0,
                     "qc-tab", pair.config, pair.status)
        lines = _dash(app, "qc-reads-pre-filtering", {"n": 1}, fp,
                      "barcode01", pair.config, pair.status, None)
        strip = _dash(app, "qc-stage-strip", fp, "barcode01", 0,
                      pair.config, pair.status)
    assert isinstance(base, dbc.Alert)
    assert "disk gone" in _all_text(base)
    assert lines[0] == "Raw reads (before filtering): error (disk gone)"
    assert dash_strip(strip) is None


# --------------------------------------------------------------------------- #
# Review Focus 3: the background worker
# --------------------------------------------------------------------------- #

@contextmanager
def _no_process_singletons():
    """Every name of the watchlist singleton and of the database-profile
    readers, in every loaded module, raises: a worker process holds
    neither."""
    names = ("get_watchlist_manager", "loaded_database_flags",
             "load_profile_for_db", "loaded_database_generates_gtdb_variants",
             "taxids_are_ncbi")

    def refuse(*_a, **_k):
        raise AssertionError("the QC worker read a process singleton")

    with ExitStack() as stack:
        for module in list(sys.modules.values()):
            for name in names:
                if callable(getattr(module, name, None)):
                    stack.enter_context(patch.object(module, name, refuse))
        yield


@pytest.mark.parametrize("name", ["chopper", "fastp", "kraken_only"])
def test_the_worker_lines_equal_the_api_view(isolated, tmp_path, app, name):
    pair = _pair(tmp_path, name)
    fp = pair.fingerprint()
    for sample in ("All Samples", "barcode01"):
        expected = [line["text"] for line in pair.view(sample)["technical"]]
        due = _dash(app, "qc-stats-due", fp, sample, 0, None, {"n": 0},
                    pair.config)
        _clear()                     # a fresh process: empty loader caches
        with _no_process_singletons():
            out = _dash(app, "qc-reads-pre-filtering", due, fp, sample,
                        pair.config, pair.status, None)
        assert list(out[:10]) == expected, sample
        assert out[10] == fp_to_store(fp)


def test_the_worker_takes_its_inputs_from_stores_only(app):
    """``update_qc_stats`` stays a background callback whose inputs are the
    six Stores the plan names."""
    spec = next(s for k, s in app.callback_map.items()
                if "qc-reads-pre-filtering" in k)
    ids = [i["id"] for i in spec["inputs"]] + [s["id"] for s in spec["state"]]
    assert ids == ["qc-stats-due", "results-fingerprint", "selected-sample",
                   "app-config", "backend-status", "qc-stats-rendered-fp"]
    source = inspect.getsource(qc_tab)
    assert "def update_qc_stats(" in source
    head = source[:source.index("def update_qc_stats(")]
    assert "background=True" in head[head.rindex("@app.callback("):]


# --------------------------------------------------------------------------- #
# The table and the charts
# --------------------------------------------------------------------------- #

_DASH_CELL_LEVELS = {"good", "fair", "poor", "not_measured"}


@pytest.mark.parametrize("name", ["fastp", "chopper", "every_status",
                                  "kraken_only"])
def test_the_table_rows_are_the_api_rows(isolated, tmp_path, app, name):
    pair = _pair(tmp_path, name)
    rows = _dash(app, "per-sample-table", pair.fingerprint(), "All Samples",
                 0, "qc-tab", pair.config, pair.status)
    api = pair.api("/qc/samples").json()["table"]["rows"]
    assert [r["sample"] for r in rows] == [r["sample"] for r in api]
    for dash_row, row in zip(rows, api):
        assert dash_row == {
            "sample": row["sample"], "display_name": row["display_name"],
            "reads_cumul": row["reads_cumul"],
            "classified_rate_cumul": row["rate_cumul"]["text"],
            "classified_rate_cumul_num": row["rate_cumul"]["value"],
            "rate_cumul_level": row["rate_cumul"]["level"],
            "reads_latest": row["reads_latest"],
            "classified_rate_latest": row["rate_latest"]["text"],
            "classified_rate_latest_num": row["rate_latest"]["value"],
            "rate_latest_level": row["rate_latest"]["level"],
            "mean_quality": row["mean_q"]["value"],
            "mean_q_level": row["mean_q"]["level"],
            "status": f"{qc_tab_status_glyph(row['status'])} "
                      f"{row['status_label']}",
            "status_code": row["status"],
        }
        assert {dash_row["rate_cumul_level"], dash_row["rate_latest_level"],
                dash_row["mean_q_level"]} <= _DASH_CELL_LEVELS


def qc_tab_status_glyph(code):
    from nanometa_live.viewmodels.qc_table import STATUS_GLYPHS
    return STATUS_GLYPHS[code]


def _series(fig):
    if not fig.data or fig.data[0].x is None:
        return None
    trace = fig.data[0]
    return ([str(x) for x in trace.x], [int(y) for y in trace.y])


def _annotations(fig):
    """Each annotation's text, the line breaks Dash puts in it read as
    spaces."""
    return [a.text.replace("<br>", " ") for a in fig.layout.annotations]


@pytest.mark.parametrize("name", ["fastp", "chopper", "kraken_only"])
def test_figures_are_built_from_the_series(isolated, tmp_path, app, name):
    """The four figures draw the API's points and bars; base pairs that were
    not measured draw no bars and say why (C1); the caption under the charts
    is the API's (C6)."""
    pair = _pair(tmp_path, name)
    fp = pair.fingerprint()
    figures = _dash(app, "cumul-reads-graph", fp, "barcode01", 0, "qc-tab",
                    pair.config, pair.status)
    caption = _dash(app, "qc-charts-caption", fp, 0, "qc-tab", pair.config)
    charts = pair.api("/qc/charts").json()["charts"]
    points, bars = charts["points"], charts["bars"]
    assert [f.layout.title.text for f in figures] == list(
        qc_charts_vm.CHART_TITLES)
    assert _series(figures[0]) == ([p["at_text"] for p in points],
                                   [p["cumul_reads"] for p in points])
    assert _series(figures[2]) == ([b["display_name"] for b in bars],
                                   [b["reads"] for b in bars])
    if charts["bases_note"] is None:
        assert _series(figures[1]) == ([p["at_text"] for p in points],
                                       [p["cumul_bases"] for p in points])
        assert _series(figures[3]) == ([b["display_name"] for b in bars],
                                       [b["bases"] for b in bars])
    else:
        for fig in (figures[1], figures[3]):
            assert _series(fig) is None
            assert _annotations(fig) == [charts["bases_note"]]
    assert caption == charts["caption"]
    if name == "kraken_only":
        assert charts["source"] == "kraken2"
        assert "not measured" in charts["bases_note"]       # C1, was x1500
        assert caption.startswith("Source: Kraken2, ")       # C6


def test_charts_without_data_state_the_views_message(isolated, tmp_path,
                                                     app):
    root = tmp_path / "empty" / "results"
    (root / "kraken2").mkdir(parents=True)
    pair = Pair(root)
    figures = _dash(app, "cumul-reads-graph", pair.fingerprint(),
                    "All Samples", 0, "qc-tab", pair.config, pair.status)
    charts = pair.api("/qc/charts").json()["charts"]
    assert charts["state"] == "empty"
    for fig in figures:
        assert _series(fig) is None
        assert _annotations(fig) == [charts["message"]]
    assert [f.layout.title.text for f in figures] == list(
        qc_charts_vm.CHART_TITLES)
    assert _dash(app, "qc-charts-caption", pair.fingerprint(), 0, "qc-tab",
                 pair.config) == ""


# --------------------------------------------------------------------------- #
# The CSV and the absence of loaders
# --------------------------------------------------------------------------- #

def test_csv_download_is_the_views_csv(isolated, tmp_path, app):
    """C10: the downloaded file is the view's CSV, the API's export."""
    pair = _pair(tmp_path, "chopper")
    for sample, path in (("barcode01", "/samples/barcode01/qc/export"),
                         ("All Samples", "/qc/export")):
        out = _dash(app, "download-qc-report", 1, sample, pair.config,
                    pair.status)
        assert out["type"] == "text/csv"
        assert out["content"] == pair.api(path).text
        label = "all_samples" if sample == "All Samples" else sample
        assert out["filename"].startswith(f"qc_report_{label}_")
        assert out["filename"].endswith(".csv")


#: The loader names a QC callback used to call itself.
_LOADERS = ("load_kraken_data", "load_fastp_data", "load_fastp_card_payloads",
            "load_seqkit_stats", "load_fastp_per_sample",
            "sample_statistics_records", "summarize_seqkit_rows",
            "get_classification_stats", "get_qc_stats", "load_chopper_counts")


def test_callbacks_call_the_view_models_and_no_loader(isolated, tmp_path,
                                                      app):
    """Every rendering callback gathers its view and calls no loader of its
    own (the main-process gate, which hands chopper's counts to the worker,
    is the one exception and is not called here)."""
    pair = _pair(tmp_path, "chopper")
    fp, cfg, status = pair.fingerprint(), pair.config, pair.status
    due = _dash(app, "qc-stats-due", fp, "barcode01", 0, None, {"n": 0}, cfg)
    called = []

    def refuse(name):
        def loader(*_a, **_k):
            called.append(name)
            raise AssertionError(f"qc_tab called {name}")
        return loader

    gathered = []
    with ExitStack() as stack:
        for name in _LOADERS:
            stack.enter_context(patch.object(qc_tab, name, refuse(name),
                                             create=True))
        for name in ("gather_qc", "gather_qc_table", "gather_qc_charts"):
            real = getattr(qc_tab, name)
            stack.enter_context(patch.object(
                qc_tab, name,
                lambda *a, _real=real, _name=name, **k: (
                    gathered.append(_name), _real(*a, **k))[1]))
        _dash(app, "cumul-reads-graph", fp, "barcode01", 0, "qc-tab", cfg,
              status)
        _dash(app, "qc-charts-caption", fp, 0, "qc-tab", cfg)
        _dash(app, "per-sample-table", fp, "barcode01", 0, "qc-tab", cfg,
              status)
        for output in ("base-quality-card-container",
                       "read-statistics-card-container",
                       "qc-after-filtering-source"):
            _dash(app, output, fp, "barcode01", 0, "qc-tab", cfg, status)
        _dash(app, "qc-stage-strip", fp, "barcode01", 0, cfg, status)
        _dash(app, "qc-action-guidance-container", fp, "barcode01", 0, cfg,
              status)
        _dash(app, "qc-reads-pre-filtering", due, fp, "barcode01", cfg,
              status, None)
        _dash(app, "download-qc-report", 1, "barcode01", cfg, status)
    assert called == []
    assert gathered.count("gather_qc_charts") == 2
    assert gathered.count("gather_qc_table") == 1
    assert gathered.count("gather_qc") == 7
    source = inspect.getsource(qc_tab)
    assert "read_csv" not in source and "* 1500" not in source
