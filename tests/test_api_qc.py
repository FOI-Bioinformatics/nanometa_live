"""GET /qc, /samples/{sample}/qc, /qc/samples, /qc/charts and the two CSV
exports.

Each route reads one ``hub.snapshot()`` and hands its results folder to the
view, so the epoch, the folder, the sample list and the data of one response
agree. A sample name from the URL is looked up in the hub's sample list
before any loader; an unknown one is HTTP 404 with a sentence. An
unexpected failure is the view's error state, never a 500, and nothing here
runs in a hub tick.
"""

import dataclasses
import importlib
import os
import subprocess
import sys
from typing import get_args
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tests import qc_trees

pytestmark = pytest.mark.unit

COMPLETED = {"running": False, "completed": True,
             "pipeline_status": "completed"}


class Backend:
    def __init__(self, status=None):
        self.status = dict(COMPLETED if status is None else status)
        self.config = None

    def get_status(self):
        return dict(self.status)


def _build(main_dir=None, status=None, **config):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend(status)
    boot = dict(config)
    if main_dir:
        boot["results_output_directory"] = str(main_dir)
    session = ConfigService(boot or None, backend=backend)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub)), hub


def _clear():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    # Sample detection raises the loader caps for the rest of the process
    # (``set_cache_capacity`` only grows them); the 96-sample trees here
    # must not leave them raised for a later test in the same worker.
    from nanometa_live.core.utils import classification_loaders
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


def _tree(tmp_path, name, sub="results"):
    return qc_trees.build_tree(tmp_path / name / sub, name)


def _get(client, path, **params):
    r = client.get(f"/api/v1{path}", params=params or None)
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def _qc_body(config, main_dir, sample, snap, *, has_output=True):
    """What the route must answer: the view model of ``gather_qc`` on the
    snapshot's folder, time and inbox count."""
    from nanometa_live.api.models import QcViewModel
    from nanometa_live.viewmodels.qc import gather_qc
    from nanometa_live.viewmodels.qc_inputs import inbox_files_from_status
    view = gather_qc(config=config, main_dir=main_dir, sample=sample,
                     has_output=has_output,
                     data_changed_at=snap.data_changed_at,
                     inbox_files=inbox_files_from_status(snap.status))
    return QcViewModel.from_view(view).model_dump(mode="json")


def _line(view, key):
    return next(line for line in view["technical"] if line["key"] == key)


# --------------------------------------------------------------------------- #
# GET /qc and GET /samples/{sample}/qc
# --------------------------------------------------------------------------- #

def test_all_samples_and_one_sample_are_the_views_of_gather_qc(
        _isolated, tmp_path):
    results = _tree(tmp_path, "fastp")
    client, hub = _build(results)
    allv = _get(client, "/qc")
    one = _get(client, "/samples/barcode01/qc")
    snap = hub.snapshot()
    config = client.app.state.config_service.effective_config(snap.status)
    for body in (allv, one):
        assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
        assert body["view"]["state"] == "ok"
    assert allv["view"] == _qc_body(config, results, None, snap)
    assert one["view"] == _qc_body(config, results, "barcode01", snap)
    a, o = allv["view"], one["view"]
    assert (a["sample"], o["sample"]) == ("All Samples", "barcode01")
    assert a["stage"]["data_changed_at"] == snap.data_changed_at is not None
    assert a["base_quality"]["source"] == "fastp"
    assert len(a["base_quality"]["curve"]) == 60
    assert a["stage"]["raw"]["count"] == 3000
    assert o["stage"]["raw"]["count"] == 1000
    assert [line["key"] for line in a["technical"]][0] == \
        "qc-reads-pre-filtering"


@pytest.mark.parametrize("name, source, raw_heading", [
    ("chopper", "seqkit", "RAW READS"),
    ("seqkit_only", "seqkit", "READS PROCESSED"),
    ("amplicon", "seqkit", "RAW READS"),
])
def test_each_qc_layout_is_its_view(_isolated, tmp_path, name, source,
                                    raw_heading):
    results = _tree(tmp_path, name)
    config = {"chopper_minlength": 200} if name == "amplicon" else {}
    client, hub = _build(results, **config)
    body = _get(client, "/qc")
    snap = hub.snapshot()
    effective = client.app.state.config_service.effective_config(snap.status)
    assert body["view"] == _qc_body(effective, results, None, snap)
    view = body["view"]
    assert view["state"] == "ok"
    assert view["base_quality"]["source"] == source
    assert view["stage"]["raw"]["heading"] == raw_heading
    assert view["amplicon_mode"] is (name == "amplicon")


def test_qc_states_are_data_not_errors(_isolated, tmp_path):
    from nanometa_live.viewmodels import organisms as ov
    from nanometa_live.viewmodels import qc as qv
    client, _hub = _build(None)
    v = _get(client, "/qc")["view"]
    assert (v["state"], v["title"], v["message"]) == (
        "no_results", qv.NO_DATA_TITLE, qv.NO_RESULTS_MESSAGE)
    assert v["stage"] is None and v["base_quality"] is None

    # barcode03 is listed by the manifest as failed and has no report.
    results = _tree(tmp_path, "kraken_only")
    qc_trees.write_manifest(results, ["barcode01", "barcode02", "barcode03"],
                            failed=["barcode03"])
    qc_trees.backdate(results)
    client, hub = _build(results)
    snap = hub.snapshot()
    assert [s.has_output for s in snap.samples
            if s.name == "barcode03"] == [False]
    v = _get(client, "/samples/barcode03/qc")["view"]
    assert (v["state"], v["sample"], v["message"]) == (
        "no_output", "barcode03", ov.NO_OUTPUT_MESSAGE)

    with patch("nanometa_live.viewmodels.qc_inputs.load_kraken_data",
               return_value=pd.DataFrame()):
        v = _get(client, "/samples/barcode01/qc")["view"]
    assert (v["state"], v["message"]) == ("not_measured",
                                          qv.NOT_MEASURED_MESSAGE)
    with patch("nanometa_live.viewmodels.qc_inputs.load_kraken_data",
               side_effect=RuntimeError("disk gone")):
        v = _get(client, "/qc")["view"]
    assert (v["state"], v["title"], v["message"]) == (
        "error", qv.ERROR_TITLE, "disk gone")
    assert v["stage"] is None


def test_an_unexpected_qc_failure_is_the_error_state(_isolated, tmp_path):
    from nanometa_live.viewmodels import qc as qv
    results = _tree(tmp_path, "fastp")
    client, _hub = _build(results)
    with patch("nanometa_live.api.qc.gather_qc",
               side_effect=RuntimeError("boom")):
        for path, sample in (("/qc", "All Samples"),
                             ("/samples/barcode02/qc", "barcode02")):
            body = _get(client, path)
            assert body["results_dir"] == results
            v = body["view"]
            assert (v["state"], v["title"], v["message"], v["sample"]) == (
                "error", qv.ERROR_TITLE, "boom", sample)
            assert v["technical"][0]["text"].endswith("error (boom)")
        assert client.get("/api/v1/samples/nope/qc").status_code == 404


def test_a_view_that_cannot_be_serialised_is_the_error_state(_isolated,
                                                            tmp_path):
    """A view the response model refuses (here a state outside the
    literal) is answered with the view's error state and the message of
    the ``response_failed`` fixtures, never a 500: on each of the three view
    routes and on an export whose CSV cannot be written."""
    from nanometa_live.api.qc import SERIALISE_FAILED
    from nanometa_live.viewmodels import qc_charts as qc
    from nanometa_live.viewmodels import qc_table as qt
    from nanometa_live.viewmodels.qc import (
        ERROR_TITLE, StatLine, error_qc_view)
    from nanometa_live.viewmodels.qc_table import QcTable
    results = _tree(tmp_path, "fastp")
    client, _hub = _build(results)
    weird = dataclasses.replace(error_qc_view(None, "x"), state="weird")
    with patch("nanometa_live.api.qc.gather_qc", return_value=weird):
        for path, sample in (("/qc", "All Samples"),
                             ("/samples/barcode01/qc", "barcode01")):
            v = _get(client, path)["view"]
            assert (v["state"], v["title"], v["message"], v["sample"]) == (
                "error", ERROR_TITLE, SERIALISE_FAILED, sample), path
    with patch("nanometa_live.api.qc.gather_qc_table",
               return_value=QcTable(state="weird", message="", rows=())):
        t = _get(client, "/qc/samples")["table"]
    assert (t["state"], t["message"], t["rows"]) == (
        "error", qt.ERROR_PREFIX + SERIALISE_FAILED, [])
    broken = dataclasses.replace(
        qc.build_qc_charts(results), state="weird")
    with patch("nanometa_live.api.qc.gather_qc_charts", return_value=broken):
        c = _get(client, "/qc/charts")["charts"]
    assert (c["state"], c["message"], c["bars"]) == (
        "error", qc.ERROR_PREFIX + SERIALISE_FAILED, [])
    # A technical line the CSV writer has no label for: qc_csv raises.
    unwritable = dataclasses.replace(
        error_qc_view(None, "x"),
        technical=(StatLine(key="no-such-line", text="x", value=1),))
    with patch("nanometa_live.api.qc.gather_qc", return_value=unwritable):
        r = client.get("/api/v1/samples/barcode01/qc/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert _csv_rows(r.text)[1] == [
        "barcode01", "State", "error", f"{ERROR_TITLE}: {SERIALISE_FAILED}"]


def test_files_awaiting_are_the_status_inbox_less_files_processed(
        _isolated, tmp_path):
    """C4 through the route: the inbox count of a run in this process less
    the five files the batch snapshots count; not measured without a run."""
    results = _tree(tmp_path, "chopper")
    running = {"running": True, "pipeline_status": "running",
               "files_waiting": 12}
    client, _hub = _build(results, status=running)
    view = _get(client, "/qc")["view"]
    assert _line(view, "qc-processed-files")["value"] == 5
    assert _line(view, "qc-waiting-files")["value"] == 7
    idle = {"running": False, "pipeline_status": "idle", "files_waiting": 12}
    client, _hub = _build(results, status=idle)
    view = _get(client, "/qc")["view"]
    assert _line(view, "qc-waiting-files")["value"] is None


# --------------------------------------------------------------------------- #
# GET /qc/samples
# --------------------------------------------------------------------------- #

def test_the_table_has_a_row_per_sample_with_every_status(_isolated,
                                                          tmp_path):
    from nanometa_live.api.models import QcTableView
    from nanometa_live.viewmodels.qc_table import gather_qc_table
    results = _tree(tmp_path, "every_status")
    client, hub = _build(results, negative_control_samples=["barcode04"])
    body = _get(client, "/qc/samples")
    snap = hub.snapshot()
    assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
    table = body["table"]
    config = client.app.state.config_service.effective_config(snap.status)
    assert table == QcTableView.from_view(gather_qc_table(
        config=config, main_dir=results)).model_dump(mode="json")
    assert table["state"] == "ok"
    rows = table["rows"]
    assert [r["sample"] for r in rows] == [s.name for s in snap.samples]
    assert [r["status"] for r in rows] == ["complete", "review", "issue",
                                           "no_data"]
    assert [r["position"] for r in rows] == [0, 1, 2, 3]
    assert {r["sample"]: r["negative_control"] for r in rows}["barcode04"]
    assert rows[3]["rate_cumul"]["value"] is None


def test_table_states_are_data_not_errors(_isolated, tmp_path):
    from nanometa_live.viewmodels import qc_table as qt
    client, _hub = _build(None)
    t = _get(client, "/qc/samples")["table"]
    assert (t["state"], t["message"], t["rows"]) == (
        "no_results", qt.NO_RESULTS_MESSAGE, [])
    empty = tmp_path / "empty" / "results"
    empty.mkdir(parents=True)
    client, _hub = _build(empty)
    t = _get(client, "/qc/samples")["table"]
    assert (t["state"], t["message"]) == ("empty", qt.EMPTY_MESSAGE)
    results = _tree(tmp_path, "every_status")
    client, _hub = _build(results)
    with patch("nanometa_live.viewmodels.qc_table.sample_statistics_records",
               side_effect=RuntimeError("disk gone")):
        t = _get(client, "/qc/samples")["table"]
    assert (t["state"], t["message"], t["rows"]) == (
        "error", qt.ERROR_PREFIX + "disk gone", [])
    with patch("nanometa_live.api.qc.gather_qc_table",
               side_effect=RuntimeError("boom")):
        t = _get(client, "/qc/samples")["table"]
    assert (t["state"], t["message"], t["rows"]) == (
        "error", qt.ERROR_PREFIX + "boom", [])


# --------------------------------------------------------------------------- #
# GET /qc/charts
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name, source, bases_measured", [
    ("fastp", "fastp", True), ("seqkit_only", "seqkit", True),
    ("kraken_only", "kraken2", False)])
def test_the_charts_are_the_views_series(_isolated, tmp_path, name, source,
                                         bases_measured):
    from nanometa_live.api.models import QcChartsView
    from nanometa_live.viewmodels.qc_charts import gather_qc_charts
    results = _tree(tmp_path, name)
    client, hub = _build(results)
    body = _get(client, "/qc/charts")
    snap = hub.snapshot()
    assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
    charts = body["charts"]
    assert charts == QcChartsView.from_view(gather_qc_charts(
        config={}, main_dir=results)).model_dump(mode="json")
    assert (charts["state"], charts["source"]) == ("ok", source)
    assert len(charts["bars"]) == len(charts["points"]) == 2
    assert (charts["bases_note"] is None) is bases_measured
    assert all((b["bases"] is not None) is bases_measured
               for b in charts["bars"])
    assert charts["caption"]


def test_chart_states_are_data_not_errors(_isolated, tmp_path):
    from nanometa_live.viewmodels import qc_charts as qc
    client, _hub = _build(None)
    c = _get(client, "/qc/charts")["charts"]
    assert (c["state"], c["message"], c["source"]) == (
        "no_results", qc.NO_RESULTS_MESSAGE, "none")
    empty = tmp_path / "empty" / "results"
    empty.mkdir(parents=True)
    client, _hub = _build(empty)
    c = _get(client, "/qc/charts")["charts"]
    assert (c["state"], c["message"], c["points"], c["bars"]) == (
        "empty", qc.EMPTY_MESSAGE, [], [])
    results = _tree(tmp_path, "fastp")
    client, _hub = _build(results)
    with patch("nanometa_live.viewmodels.qc_charts.load_fastp_per_sample",
               side_effect=RuntimeError("disk gone")):
        c = _get(client, "/qc/charts")["charts"]
    assert (c["state"], c["message"]) == ("error",
                                          qc.ERROR_PREFIX + "disk gone")
    with patch("nanometa_live.api.qc.gather_qc_charts",
               side_effect=RuntimeError("boom")):
        c = _get(client, "/qc/charts")["charts"]
    assert (c["state"], c["message"], c["source"], c["bars"]) == (
        "error", qc.ERROR_PREFIX + "boom", "none", [])


# --------------------------------------------------------------------------- #
# The CSV exports
# --------------------------------------------------------------------------- #

def test_export_is_the_views_csv(_isolated, tmp_path):
    from nanometa_live.viewmodels.qc import gather_qc, qc_csv
    from nanometa_live.viewmodels.qc_inputs import inbox_files_from_status
    results = _tree(tmp_path, "chopper")
    client, hub = _build(results)
    snap = hub.snapshot()
    config = client.app.state.config_service.effective_config(snap.status)
    for path, sample, name in (
            ("/qc/export", None, "all_samples"),
            ("/samples/barcode02/qc/export", "barcode02", "barcode02")):
        r = client.get(f"/api/v1{path}")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/csv")
        assert r.headers["content-disposition"] == (
            f'attachment; filename="qc_report_{name}.csv"')
        expected = qc_csv(gather_qc(
            config=config, main_dir=results, sample=sample,
            data_changed_at=snap.data_changed_at,
            inbox_files=inbox_files_from_status(snap.status)))
        assert r.text == expected
        assert r.text.startswith("sample,metric,value,text\n")
        assert len(r.text.splitlines()) > 5
    assert client.get("/api/v1/samples/nope/qc/export").status_code == 404


def test_an_export_names_no_unsafe_character(_isolated, tmp_path):
    from nanometa_live.api.qc import qc_export_filename
    assert qc_export_filename(None) == "qc_report_all_samples.csv"
    assert qc_export_filename('bar"code\r\n01') == "qc_report_barcode01.csv"
    # A sample's name with no safe character left is not "all samples".
    assert qc_export_filename("..") == "qc_report_sample.csv"
    assert qc_export_filename('"\r\n') == "qc_report_sample.csv"


def test_an_unexpected_export_failure_is_the_error_views_csv(_isolated,
                                                             tmp_path):
    from nanometa_live.viewmodels.qc import error_qc_view, qc_csv
    results = _tree(tmp_path, "chopper")
    client, _hub = _build(results)
    with patch("nanometa_live.api.qc.gather_qc",
               side_effect=RuntimeError("boom")):
        r = client.get("/api/v1/qc/export")
    assert r.status_code == 200
    assert r.text == qc_csv(error_qc_view(None, "boom"))


def _csv_rows(text):
    import csv
    import io
    return list(csv.reader(io.StringIO(text)))


def test_a_csv_of_a_view_that_is_not_ok_states_its_state(_isolated,
                                                         tmp_path):
    """A file of a view that states no numbers says why: its state, title
    and message, under the header. An ok view's file has no such row."""
    from nanometa_live.viewmodels import qc as qv
    rows = _csv_rows(qv.qc_csv(qv.error_qc_view("barcode02", "disk gone")))
    assert rows == [["sample", "metric", "value", "text"],
                    ["barcode02", qv.CSV_STATE_METRIC, "error",
                     f"{qv.ERROR_TITLE}: disk gone"]]
    client, _hub = _build(None)
    r = client.get("/api/v1/qc/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert _csv_rows(r.text)[1:] == [
        ["All Samples", qv.CSV_STATE_METRIC, "no_results",
         f"{qv.NO_DATA_TITLE}: {qv.NO_RESULTS_MESSAGE}"]]
    results = _tree(tmp_path, "chopper")
    client, _hub = _build(results)
    rows = _csv_rows(client.get("/api/v1/qc/export").text)
    assert qv.CSV_STATE_METRIC not in {row[1] for row in rows}


# --------------------------------------------------------------------------- #
# The sample gate, one snapshot per response, the tick
# --------------------------------------------------------------------------- #

_LOADERS = [
    "nanometa_live.api.qc.gather_qc",
    "nanometa_live.viewmodels.qc.load_qc_inputs",
    "nanometa_live.viewmodels.qc_inputs.load_kraken_data",
    "nanometa_live.viewmodels.qc_inputs.load_fastp_data",
    "nanometa_live.viewmodels.qc_inputs.load_fastp_card_payloads",
    "nanometa_live.viewmodels.qc_inputs.load_seqkit_stats",
    "nanometa_live.viewmodels.qc_inputs.load_chopper_counts",
    "nanometa_live.viewmodels.qc.sample_has_report_file",
]


def test_unknown_sample_is_404_and_calls_no_loader(_isolated, tmp_path):
    results = _tree(tmp_path, "fastp")
    # "elsewhere" is a barcode of an older results folder, not this one.
    other = qc_trees.build_tree(tmp_path / "old" / "results", "chopper")
    qc_trees.write_kreport(other, "elsewhere", 10, 10)
    client, _hub = _build(results)
    _get(client, "/qc")  # the hub has ticked; its sample list is known
    # ".." is sent encoded: the client would resolve a bare one.
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples",
             "elsewhere", "BARCODE01", "barcode01%2F..%2Fbarcode02"]
    patches = [patch(n) for n in _LOADERS]
    mocks = [p.start() for p in patches]
    try:
        for name in names:
            for suffix in ("qc", "qc/export"):
                r = client.get(f"/api/v1/samples/{name}/{suffix}")
                assert r.status_code == 404, (name, suffix)
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/nope/qc")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_one_snapshot_per_response(_isolated, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick:
    every route answers with A's folder, epoch and data, and a sample that
    exists only in B is 404."""
    a = _tree(tmp_path, "fastp")
    b = qc_trees.build_tree(tmp_path / "b" / "results", "chopper")
    qc_trees.write_kreport(b, "onlyb", 50, 50)
    qc_trees.backdate(b)
    client, _hub = _build(a)
    session = client.app.state.config_service
    paths = ["/qc", "/samples/barcode01/qc", "/qc/samples", "/qc/charts"]
    before = {p: _get(client, p) for p in paths}
    exports = {p: client.get(f"/api/v1{p}").text
               for p in ("/qc/export", "/samples/barcode01/qc/export")}
    assert before["/qc"]["results_dir"] == a
    session.adopt_launch({"results_output_directory": b})
    after = {p: _get(client, p) for p in paths}
    assert after == before
    for p in paths:
        assert after[p]["results_dir"] == a, p
    assert {p: client.get(f"/api/v1{p}").text for p in exports} == exports
    assert before["/qc/charts"]["charts"]["source"] == "fastp"
    assert client.get("/api/v1/samples/onlyb/qc").status_code == 404
    assert client.get("/api/v1/samples/onlyb/qc/export").status_code == 404


def test_routes_add_nothing_to_the_tick(_isolated, tmp_path):
    """A real tick over a tree with QC data calls none of the routes' view
    builders. Recording mocks: the hub catches Exception, so a patch that
    raises could not fail this test."""
    results = _tree(tmp_path, "chopper")
    _client, hub = _build(results)
    names = [
        "nanometa_live.viewmodels.qc.gather_qc",
        "nanometa_live.viewmodels.qc.load_qc_inputs",
        "nanometa_live.viewmodels.qc_inputs.load_qc_inputs",
        "nanometa_live.viewmodels.qc_inputs.load_chopper_counts",
        "nanometa_live.viewmodels.qc_inputs._processed_files",
        "nanometa_live.viewmodels.qc_table.gather_qc_table",
        "nanometa_live.viewmodels.qc_table.build_qc_table",
        "nanometa_live.viewmodels.qc_table.sample_statistics_records",
        "nanometa_live.viewmodels.qc_charts.gather_qc_charts",
        "nanometa_live.viewmodels.qc_charts.build_qc_charts",
        "nanometa_live.api.qc.gather_qc",
        "nanometa_live.api.qc.gather_qc_table",
        "nanometa_live.api.qc.gather_qc_charts",
    ]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        hub.tick()
        assert hub.snapshot().samples
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


def test_the_hub_module_does_not_import_the_qc_routes():
    code = ("import sys, nanometa_live.api.hub; "
            "print('nanometa_live.api.qc' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["False"]


# --------------------------------------------------------------------------- #
# The models
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("module, dc_name, model_name", [
    ("qc", "QcView", "QcViewModel"),
    ("qc", "StageSlot", "QcStageSlotView"),
    ("qc", "StageStrip", "QcStageStripView"),
    ("qc", "Guidance", "QcGuidanceView"),
    ("qc", "StatLine", "QcStatLineView"),
    ("qc_cards", "Banded", "QcBandedView"),
    ("qc_cards", "ReadSetNote", "QcReadSetNoteView"),
    ("qc_cards", "BaseQualityView", "QcBaseQualityView"),
    ("qc_cards", "ReadStatisticsView", "QcReadStatisticsView"),
    ("qc_table", "QcTableRow", "QcTableRowView"),
    ("qc_table", "QcTable", "QcTableView"),
    ("qc_charts", "QcPoint", "QcPointView"),
    ("qc_charts", "QcBar", "QcBarView"),
    ("qc_charts", "QcCharts", "QcChartsView")])
def test_models_carry_exactly_the_dataclass_fields(module, dc_name,
                                                   model_name):
    from nanometa_live.api import models
    vm = importlib.import_module(f"nanometa_live.viewmodels.{module}")
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    assert dc_fields == set(getattr(models, model_name).model_fields)


def test_the_literals_are_the_view_models_words():
    from nanometa_live.api import models
    from nanometa_live.viewmodels import qc, qc_cards, qc_charts, qc_table
    assert set(get_args(models.QcLevel)) == set(qc_cards.Q_LABELS)
    assert set(get_args(models.QcLevel)) == set(qc_table.LEVEL_LABELS)
    assert set(get_args(models.QcTableStatus)) == set(qc_table.STATUS_LABELS)
    # Every status is ranked but No Data, which has no rate to rank (None).
    assert set(get_args(models.QcTableStatus)) - {qc_table.STATUS_NO_DATA} == set(qc_table.STATUS_RANKS)
    assert set(get_args(models.QcGuidanceTone)) == {
        qc.TONE_NONE, qc.TONE_GOOD, qc.TONE_REVIEW, qc.TONE_ACTION}
    assert set(get_args(models.QcCardSource)) == {qc_cards.SOURCE_FASTP,
                                                  qc_cards.SOURCE_SEQKIT}
    assert set(get_args(models.QcChartsSource)) == {
        qc_charts.SOURCE_FASTP, qc_charts.SOURCE_SEQKIT,
        qc_charts.SOURCE_KRAKEN2, qc_charts.SOURCE_NONE}
    assert set(get_args(models.QcTableState)) == {
        qc_table.STATE_OK, qc_table.STATE_NO_RESULTS, qc_table.STATE_EMPTY,
        qc_table.STATE_ERROR}
    assert set(get_args(models.QcChartsState)) == {
        qc_charts.STATE_OK, qc_charts.STATE_NO_RESULTS,
        qc_charts.STATE_EMPTY, qc_charts.STATE_ERROR}


def test_the_same_failure_is_logged_once(_isolated, tmp_path, caplog):
    results = _tree(tmp_path, "fastp")
    client, _hub = _build(results)
    targets = ("gather_qc", "gather_qc_table", "gather_qc_charts")
    paths = ("/qc", "/qc/samples", "/qc/charts")
    for target, path in zip(targets, paths):
        caplog.clear()
        with patch(f"nanometa_live.api.qc.{target}",
                   side_effect=RuntimeError(f"same {target}")), \
                caplog.at_level("WARNING", logger="nanometa_live.api.qc"):
            for _ in range(3):
                assert client.get(f"/api/v1{path}").status_code == 200
        assert len([x for x in caplog.records
                    if f"same {target}" in x.getMessage()]) == 1, target


def test_a_loader_failure_is_logged_once_per_message(_isolated, tmp_path,
                                                     caplog):
    """The view models catch a loader's failure and return their error
    state (logged at DEBUG there), so the routes log the error state they
    receive: one WARNING per message, across repeated requests, and a
    second one for a different message (final review of plan 3c, item 1)."""
    results = _tree(tmp_path, "fastp")
    client, _hub = _build(results)
    cases = (
        ("nanometa_live.viewmodels.qc_inputs.load_fastp_data", "/qc"),
        ("nanometa_live.viewmodels.qc_table.sample_statistics_records",
         "/qc/samples"),
        ("nanometa_live.viewmodels.qc_charts._collect", "/qc/charts"),
    )
    for target, path in cases:
        for message in ("first", "second"):
            text = f"{message} loader failure of {path}"
            caplog.clear()
            with patch(target, side_effect=RuntimeError(text)), \
                    caplog.at_level("WARNING", logger="nanometa_live.api.qc"):
                for _ in range(3):
                    response = client.get(f"/api/v1{path}")
                    assert response.status_code == 200
            body = response.json()
            state = (body["view"]["state"] if path == "/qc"
                     else body["table" if path == "/qc/samples"
                               else "charts"]["state"])
            assert state == "error", (path, body)
            warnings = [x for x in caplog.records
                        if x.levelname == "WARNING" and text in x.getMessage()]
            assert len(warnings) == 1, (path, message,
                                        [x.getMessage() for x in caplog.records])


# --------------------------------------------------------------------------- #
# Budgets at 96 samples
# --------------------------------------------------------------------------- #

#: Characters in each sample name of the 96-sample trees (``barcodeNN``).
NAME_LENGTH = len("barcode01")


@pytest.mark.parametrize("layout", ["seqkit_chopper", "fastp"])
def test_payload_budgets_at_96(_isolated, tmp_path, layout):
    """96 barcodes (names of ``NAME_LENGTH`` = 9 characters), each with a
    Kraken2 report of 129 species and the QC output of ``layout``: SeqKit
    statistics with chopper's counts, or a fastp report whose quality
    curve has 300 positions (150 are sent)."""
    results = qc_trees.tree_96(tmp_path / layout / "results", layout)
    assert {len(n) for n in qc_trees.scale_names()} == {NAME_LENGTH}
    client, _hub = _build(results, negative_control_samples=["barcode96"])
    budgets = {"/qc/samples": 64_000, "/qc/charts": 32_000,
               "/samples/barcode48/qc": 16_000, "/qc": 16_000}
    sizes, bodies = {}, {}
    for path in budgets:
        r = client.get(f"/api/v1{path}")
        assert r.status_code == 200, path
        sizes[path], bodies[path] = len(r.content), r.json()
    assert len(bodies["/qc/samples"]["table"]["rows"]) == 96
    charts = bodies["/qc/charts"]["charts"]
    assert len(charts["bars"]) == len(charts["points"]) == 96
    assert charts["source"] == ("fastp" if layout == "fastp" else "seqkit")
    view = bodies["/samples/barcode48/qc"]["view"]
    assert view["state"] == "ok"
    if layout == "fastp":
        assert len(view["base_quality"]["curve"]) == 150
    assert all(sizes[p] <= b for p, b in budgets.items()), sizes
    print(f"\n{layout} payload sizes (bytes): {sizes}")


#: A warm per-sample request on ``tree_96`` with 96 batch snapshots made
#: 110 ``os.stat`` calls when measured (2026-11-29): 14 for the view's
#: loaders and one per snapshot (96), whose memo still stats each file to
#: see whether it changed. The limit leaves 15 for a new lookup; the other
#: work a warm request must not do is none at all.
WARM_STAT_LIMIT = 125


def test_warm_sample_view_does_bounded_work_at_96(_isolated, tmp_path):
    """A warm ``GET /samples/{sample}/qc`` on the 96-barcode tree of the
    browser tests (SeqKit, chopper's counts, Kraken2 reports of 129
    species) with 96 real-time batch snapshots: after one warm-up request,
    it parses no report and no snapshot, opens no file and makes at most
    ``WARM_STAT_LIMIT`` ``os.stat`` calls. The per-sample view has no memo;
    the loaders' caches and the snapshot memo make it cheap.

    Controller ruling (plan 3c, Task 6): the suite asserts the request's
    work, not its time, since under pytest-xdist both the wall clock and
    the CPU time measure the other workers. The 5 ms wall-clock budget is
    the serial check ``scripts/perf/qc_request_time.py``."""
    from scripts.perf.instrument import count_syscalls
    results = qc_trees.tree_96(tmp_path / "warm" / "results", batches=96)
    client, _hub = _build(results)
    path = "/api/v1/samples/barcode48/qc"
    assert client.get(path).status_code == 200
    with count_syscalls() as counted:
        r = client.get(path)
    assert r.status_code == 200
    assert r.json()["view"]["state"] == "ok"
    counts = counted.as_dict()
    assert counts["pandas.read_csv"] == 0, counts   # no report parsed
    assert counts["json.load"] == 0, counts         # no snapshot parsed
    assert counts["builtins.open"] == 0, counts
    # At least one stat per snapshot: the counter saw the request's work.
    assert 96 <= counts["os.stat"] <= WARM_STAT_LIMIT, counts


# --------------------------------------------------------------------------- #
# The fixtures
# --------------------------------------------------------------------------- #

def _fixtures(group):
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent / "fixtures" / "api"
    return {p.stem.split(".", 1)[1]: json.loads(p.read_text())
            for p in root.glob(f"{group}.*.json")}


def test_the_qc_fixtures_hold_what_the_brief_names():
    from nanometa_live.api import models
    qc = _fixtures("qc")
    assert {"all_samples", "fastp", "chopper", "seqkit_only", "amplicon",
            "read_set_mismatch", "not_measured", "no_output",
            "error"} <= set(qc)
    assert {b["view"]["state"] for b in qc.values()} == set(
        get_args(models.QcState))
    assert qc["amplicon"]["view"]["amplicon_mode"] is True
    assert qc["read_set_mismatch"]["view"]["base_quality"]["read_set"][
        "mismatch"]
    assert qc["fastp"]["view"]["base_quality"]["source"] == "fastp"
    samples = _fixtures("qc_samples")
    assert {"every_status", "ninety_six", "empty"} <= set(samples)
    assert {r["status"] for r in samples["every_status"]["table"]["rows"]} \
        == set(get_args(models.QcTableStatus))
    assert len(samples["ninety_six"]["table"]["rows"]) == 96
    assert {b["table"]["state"] for b in samples.values()} == set(
        get_args(models.QcTableState))
    charts = _fixtures("qc_charts")
    assert {"fastp", "seqkit", "kraken2_only", "empty"} <= set(charts)
    assert {b["charts"]["source"] for b in charts.values()} == set(
        get_args(models.QcChartsSource))
    assert {b["charts"]["state"] for b in charts.values()} == set(
        get_args(models.QcChartsState))
