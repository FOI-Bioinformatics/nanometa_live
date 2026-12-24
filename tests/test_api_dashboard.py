"""GET /dashboard, /samples/{sample}/dashboard, /dashboard/samples,
/run/notices and the three pathogen report routes.

Each route reads one ``hub.snapshot()`` and hands its results folder to the
view, so the epoch, the folder, the sample list and the data of one response
agree. A sample name from the URL is looked up in the hub's sample list and a
taxid or entry key in the view it belongs to before any loader; an unknown
one is HTTP 404 with a sentence. An unexpected failure is the view's error
state, never a 500. Nothing here runs in a hub tick.
"""

import dataclasses
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.organism_trees import (
    backdate, build_watchlist_manager, scale_watchlist, watchlist_entries,
    write_results_tree,
)
from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    more_trees, world,
)

pytestmark = pytest.mark.unit

COMPLETED = {"running": False, "completed": True,
             "pipeline_status": "completed"}
REPORT_ROUTES = ("alerts", "organisms", "watched")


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
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()
    organisms_memo._memo.clear()
    dashboard_helpers._pathogen_check_memo.clear()


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers as dh
    from nanometa_live.core.utils import alert_engine as ae
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.watchlist import watchlist_manager
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(ae, "_alert_engine", ae.AlertEngine())
    # A run-wide quality score below the target, so a quality notice shows.
    monkeypatch.setattr(dh, "_estimate_quality_score", lambda *a, **k: 50)
    _clear()
    yield watchlist_manager
    _clear()


def _install_watchlist(monkeypatch, wm_module, watched):
    manager = build_watchlist_manager(watchlist_entries(watched))
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)


SAMPLES = ["barcode01", "barcode02", "barcode03"]


@pytest.fixture
def tree_client(_isolated, monkeypatch, tmp_path):
    """Three samples of 200 species carrying 3 watched organisms above
    their thresholds; barcode03 is a declared negative control."""
    watched = scale_watchlist(3)
    results = write_results_tree(tmp_path / "a", SAMPLES, 200, 20, 5,
                                 watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, hub = _build(results, negative_control_samples=["barcode03"],
                         min_reads_for_validation=10)
    return client, hub, results


def _get(client, path, **params):
    r = client.get(f"/api/v1{path}", params=params or None)
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def _first_card(client):
    cards = _get(client, "/alerts")["panel"]["cards"]
    assert cards
    return cards[0]


def _report_path(route, key):
    return f"/{route}/{key}/report"


# --------------------------------------------------------------------------- #
# The Dashboard
# --------------------------------------------------------------------------- #

def test_all_samples_and_one_sample_answer_with_their_own_views(tree_client):
    client, hub, results = tree_client
    allv = _get(client, "/dashboard")
    one = _get(client, "/samples/barcode01/dashboard")
    snap = hub.snapshot()
    for body in (allv, one):
        assert (body["epoch"], body["results_dir"]) == (snap.epoch,
                                                        str(results))
        assert body["view"]["state"] == "ok"
    a, o = allv["view"], one["view"]
    assert (a["sample"], o["sample"]) == ("All Samples", "barcode01")
    assert a["sequences_analysed"] > o["sequences_analysed"] > 0
    assert a["organisms_found"] >= o["organisms_found"] > 0
    assert a["data_changed_at"] == snap.data_changed_at
    assert a["quality"]["level"] == "pending"
    assert a["waiting"] is None


def test_the_sequences_analysed_are_the_verdicts_definition(tree_client):
    """Root plus unclassified of the aggregate, as the verdict counts them."""
    client, hub, _ = tree_client
    view = _get(client, "/dashboard")["view"]
    assert view["sequences_analysed"] == hub.snapshot().verdict_total_reads


def _with_failed_sample(root):
    """barcode01 and barcode02 with reports; barcode03, which the manifest
    records as failed, without one."""
    results = write_results_tree(root, ["barcode01", "barcode02"], 50, 5, 3)
    canonical = results / "canonical"
    canonical.mkdir()
    (canonical / "_manifest.json").write_text(json.dumps({
        "samples": ["barcode01", "barcode02", "barcode03"],
        "failed_samples": ["barcode03"]}))
    backdate(results)
    return results


def test_dashboard_states_are_data_not_errors(_isolated, tmp_path):
    from nanometa_live.viewmodels import dashboard as dv
    client, _hub = _build(None)
    v = _get(client, "/dashboard")["view"]
    assert (v["state"], v["title"], v["message"]) == (
        "no_results", dv.NO_DATA_TITLE, dv.NO_RESULTS_MESSAGE)
    assert v["sequences_analysed"] is None and v["organisms_found"] is None

    client, _hub = _build(_with_failed_sample(tmp_path / "c"))
    v = _get(client, "/samples/barcode03/dashboard")["view"]
    assert (v["state"], v["sample"]) == ("no_output", "barcode03")
    assert v["sequences_analysed"] is None

    import pandas as pd
    with patch("nanometa_live.viewmodels.dashboard.load_kraken_data",
               return_value=pd.DataFrame()):
        v = _get(client, "/samples/barcode01/dashboard")["view"]
    assert (v["state"], v["message"]) == ("not_measured",
                                          dv.NOT_MEASURED_MESSAGE)
    with patch("nanometa_live.viewmodels.dashboard.load_kraken_data",
               side_effect=RuntimeError("disk gone")):
        v = _get(client, "/dashboard")["view"]
    assert (v["state"], v["title"], v["message"]) == (
        "error", dv.ERROR_TITLE, "disk gone")


def test_an_unexpected_dashboard_failure_is_the_error_state(tree_client):
    from nanometa_live.viewmodels import dashboard as dv
    client, _hub, results = tree_client
    with patch("nanometa_live.api.dashboard.gather_dashboard",
               side_effect=RuntimeError("boom")):
        for path, sample in (("/dashboard", "All Samples"),
                             ("/samples/barcode02/dashboard", "barcode02")):
            body = _get(client, path)
            assert body["results_dir"] == str(results)
            v = body["view"]
            assert (v["state"], v["title"], v["message"], v["sample"]) == (
                "error", dv.ERROR_TITLE, "boom", sample)
            assert v["sequences_analysed"] is None
            assert v["quality"]["level"] == "error"
    # an unknown sample stays a 404 even then
    with patch("nanometa_live.api.dashboard.gather_dashboard",
               side_effect=RuntimeError("boom")):
        assert client.get("/api/v1/samples/nope/dashboard").status_code == 404


def test_the_waiting_sentence_follows_the_runs_start(_isolated, tmp_path):
    """While a run is active and no batch has been written, within ten
    minutes of the status's start time (Dash's ``start_time``)."""
    from nanometa_live.viewmodels import dashboard as dv
    empty = tmp_path / "empty"
    empty.mkdir()
    now = datetime.now()
    for started, expected in ((None, dv.WAITING_SENTENCE),
                              (now - timedelta(minutes=2),
                               dv.WAITING_SENTENCE),
                              (now - timedelta(minutes=11), None)):
        status = {"running": True, "pipeline_status": "running"}
        if started is not None:
            status["start_time"] = started.isoformat()
        client, _hub = _build(empty, status=status)
        assert _get(client, "/dashboard")["view"]["waiting"] == expected


# --------------------------------------------------------------------------- #
# The sample table
# --------------------------------------------------------------------------- #

def test_the_sample_table_has_a_row_per_listed_sample(tree_client):
    client, hub, results = tree_client
    body = _get(client, "/dashboard/samples")
    snap = hub.snapshot()
    assert (body["epoch"], body["results_dir"], body["error"]) == (
        snap.epoch, str(results), None)
    rows = body["rows"]
    assert [r["sample"] for r in rows] == [s.name for s in snap.samples]
    assert {r["sample"]: r["negative_control"] for r in rows} == {
        "barcode01": False, "barcode02": False, "barcode03": True}
    for r in rows:
        assert isinstance(r["reads"], int) and r["reads"] > 0
        assert r["status"] and r["status_label"] and r["grade_label"]


def test_the_sample_table_without_results_has_no_rows(_isolated):
    client, _hub = _build(None)
    body = _get(client, "/dashboard/samples")
    assert (body["rows"], body["error"]) == ([], None)


def test_an_unexpected_sample_table_failure_is_its_error(tree_client):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.dashboard.gather_sample_table",
               side_effect=RuntimeError("boom")):
        body = _get(client, "/dashboard/samples")
    assert (body["rows"], body["error"]) == ([], "boom")


def test_the_sample_table_is_built_once_per_epoch(tree_client):
    from nanometa_live.viewmodels import dashboard as dv
    client, hub, results = tree_client
    hub.tick()  # the loaders' freshness epoch is no longer 0
    with patch.object(dv, "build_sample_table",
                      wraps=dv.build_sample_table) as build:
        first = _get(client, "/dashboard/samples")
        second = _get(client, "/dashboard/samples")
        assert build.call_count == 1
        assert first == second
        # A report re-dated (still settled): the tree's fingerprint moves.
        report = results / "kraken2" / "barcode02.kraken2.report.txt"
        later = time.time() - 20
        os.utime(report, (later, later))
        hub.tick()
        assert hub.snapshot().epoch > first["epoch"]
        _get(client, "/dashboard/samples")
        assert build.call_count == 2


# --------------------------------------------------------------------------- #
# The general alerts
# --------------------------------------------------------------------------- #

def test_notices_are_the_groups_with_each_notice_once(tree_client):
    from nanometa_live.viewmodels import notices as nv
    client, hub, results = tree_client
    body = _get(client, "/run/notices")
    snap = hub.snapshot()
    assert (body["epoch"], body["results_dir"]) == (snap.epoch, str(results))
    assert "notices" not in body
    groups = body["groups"]
    headings = [g["heading"] for g in groups]
    assert headings[:2] == ["Pathogen Alerts", "Quality Alerts"]
    total = sum(len(g["notices"]) for g in groups)
    assert body["count"] == total > 0
    assert body["level"] == "critical"
    assert isinstance(body["computed_at"], float)
    # Under the alert panel's cap nothing is hidden and no "more" is said.
    assert all((g["hidden_count"], g["hidden_text"]) == (0, None)
               for g in groups)
    assert not any("more watched organisms" in n["message"]
                   for g in groups for n in g["notices"])
    quality = [n["message"] for g in groups if g["kind"] == "quality"
               for n in g["notices"]]
    assert any("estimated" in m for m in quality), quality
    for g in groups:
        for n in g["notices"]:
            assert n["level"] in nv.LEVELS and n["icon"] == nv.LEVEL_ICONS[
                n["level"]]


def test_notices_without_a_list_are_empty(_isolated):
    client, _hub = _build(None)
    body = _get(client, "/run/notices")
    assert (body["groups"], body["count"], body["level"],
            body["computed_at"]) == ([], 0, None, None)


def test_an_unexpected_notices_failure_is_one_critical_notice(tree_client):
    from nanometa_live.viewmodels import notices as nv
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.dashboard.gather_notices",
               side_effect=RuntimeError("boom")):
        body = _get(client, "/run/notices")
    (group,) = body["groups"]
    (notice,) = group["notices"]
    assert (group["kind"], group["heading"]) == ("pipeline", "Pipeline Alerts")
    assert notice["level"] == "critical"
    assert notice["message"] == nv.ERROR_MESSAGE.format(error="boom")
    assert (body["count"], body["level"]) == (1, "critical")


# --------------------------------------------------------------------------- #
# The pathogen report
# --------------------------------------------------------------------------- #

def test_an_alert_cards_report(tree_client):
    client, _hub, results = tree_client
    card = _first_card(client)
    body = _get(client, _report_path("alerts", card["taxid"]))
    assert (body["opened_from"], body["sample"], body["results_dir"]) == (
        "alert", "All Samples", str(results))
    report = body["report"]
    assert report["state"] == "pathogen"
    assert report["reads"] == card["reads"]
    assert report["generated_at_text"]
    assert {s["name"] for s in report["samples"]} == {
        s["sample"] for s in card["samples"]}
    one = _get(client, _report_path("alerts", card["taxid"]),
               sample="barcode01")
    assert one["sample"] == "barcode01"
    assert one["report"]["reads"] < report["reads"]


def test_a_report_names_its_negative_control(tree_client):
    client, _hub, _ = tree_client
    card = _first_card(client)
    report = _get(client, _report_path("alerts", card["taxid"]))["report"]
    controls = {s["name"]: s["negative_control"] for s in report["samples"]}
    assert controls.get("barcode03") is True
    assert controls.get("barcode01") is False


def test_an_organism_rows_report_and_a_watched_cards_report(tree_client):
    client, _hub, _ = tree_client
    view = _get(client, "/organisms")["view"]
    row = next(r for r in view["rows"] if not r["watched"])
    body = _get(client, _report_path("organisms", row["taxid"]))
    assert body["opened_from"] == "organism"
    assert body["report"]["state"] == "not_watched"
    assert body["report"]["reads"] == row["reads"]
    watched = view["watched"][0]
    body = _get(client, _report_path("watched", watched["entry_key"]))
    assert body["opened_from"] == "watched"
    assert body["report"]["state"] == "pathogen"
    assert body["report"]["reads"] == watched["reads"]


def test_an_unexpected_report_failure_is_the_error_report(tree_client):
    from nanometa_live.viewmodels import pathogen_report as pr
    client, _hub, _ = tree_client
    card = _first_card(client)
    with patch("nanometa_live.api.dashboard.gather_pathogen_report",
               side_effect=RuntimeError("boom")):
        body = _get(client, _report_path("alerts", card["taxid"]))
    report = body["report"]
    assert (report["state"], report["taxid"]) == ("error", card["taxid"])
    assert report["notes"] == [pr.ERROR_NOTE.format(reason="boom")]


def test_a_watched_report_carries_its_entry_key_not_a_taxid(tree_client):
    """The watched route is opened by the manager's key, which is not a
    taxid: the report's ``taxid`` is null and ``entry_key`` holds the key,
    in the report and in the error report of a failed response."""
    client, _hub, _ = tree_client
    watched = _get(client, "/organisms")["view"]["watched"][0]
    key = watched["entry_key"]
    report = _get(client, _report_path("watched", key))["report"]
    assert (report["taxid"], report["entry_key"]) == (None, key)
    assert report["shown_taxid"] == watched["ncbi_taxid"]
    from nanometa_live.api.models import PathogenReportView
    real = PathogenReportView.from_report
    calls = []

    def fail_once(r):
        calls.append(r.state)
        if len(calls) == 1:
            raise ValueError("bad conversion")
        return real(r)

    with patch("nanometa_live.api.dashboard.PathogenReportView.from_report",
               side_effect=fail_once):
        failed = _get(client, _report_path("watched", key))["report"]
    assert failed["state"] == "error"
    assert (failed["taxid"], failed["shown_taxid"], failed["entry_key"]) == (
        None, None, key)
    assert "TaxID" not in failed["name"]
    # An alert's or a row's report names its taxid and no entry key.
    card = _first_card(client)
    alert = _get(client, _report_path("alerts", card["taxid"]))["report"]
    assert (alert["taxid"], alert["entry_key"]) == (card["taxid"], None)


def _loader_patches():
    """Recording mocks on every loader and gatherer a route could reach."""
    names = [
        "nanometa_live.viewmodels.dashboard.load_kraken_data",
        "nanometa_live.viewmodels.dashboard.sample_has_report_file",
        "nanometa_live.viewmodels.dashboard.sample_measures",
        "nanometa_live.viewmodels.organisms.load_kraken_data",
        "nanometa_live.viewmodels.pathogen_report.load_kraken_data",
        "nanometa_live.viewmodels.pathogen_report.gather_organisms",
        "nanometa_live.api.dashboard.gather_dashboard",
        "nanometa_live.api.dashboard.gather_pathogen_report",
    ]
    return [patch(n) for n in names]


def _calls(mocks):
    return sum(m.call_count for m in mocks)


def test_unknown_sample_is_404_and_calls_no_loader(tree_client, tmp_path):
    client, _hub, _ = tree_client
    other = write_results_tree(tmp_path / "b", ["elsewhere"], 50, 5, 3)
    assert other.exists()
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples",
             "elsewhere", "BARCODE01", "barcode01%2F..%2Fbarcode02"]
    card = _first_card(client)
    patches = _loader_patches()
    mocks = [p.start() for p in patches]
    try:
        for name in names:
            r = client.get(f"/api/v1/samples/{name}/dashboard")
            assert r.status_code == 404, name
        for name in ("nope", "All Samples", "elsewhere", "../barcode01"):
            for route in REPORT_ROUTES:
                r = client.get(f"/api/v1/{route}/{card['taxid']}/report",
                               params={"sample": name})
                assert r.status_code == 404, (route, name)
        assert _calls(mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/nope/dashboard")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_unknown_taxid_is_404_and_calls_no_loader(tree_client):
    client, _hub, _ = tree_client
    patches = _loader_patches()[:6]  # the view itself is the gate
    mocks = [p.start() for p in patches]
    try:
        for taxid in (999999, 0, -5):
            r = client.get(f"/api/v1/alerts/{taxid}/report")
            assert r.status_code == 404, taxid
            assert r.json()["detail"] == (
                f"No alert card or watched entry for taxid {taxid}.")
        assert _calls(mocks) == 0
    finally:
        for p in patches:
            p.stop()
    assert client.get("/api/v1/alerts/abc/report").status_code == 422


def test_unknown_row_is_404_and_makes_no_uncached_load(tree_client):
    from nanometa_live.core.utils import classification_loaders as cl
    client, _hub, _ = tree_client
    _get(client, "/organisms")  # warms the caches
    with patch.object(cl, "_parse_kraken2_report_uncached",
                      wraps=cl._parse_kraken2_report_uncached) as parse:
        r = client.get("/api/v1/organisms/999999/report")
        assert r.status_code == 404
        assert r.json()["detail"] == "No organism with taxid 999999 is shown."
        r = client.get("/api/v1/watched/999999/report")
        assert r.status_code == 404
        assert r.json()["detail"] == "No watched entry with key 999999 is shown."
    assert parse.call_count == 0


# --------------------------------------------------------------------------- #
# One snapshot per response; the tick; the import graph
# --------------------------------------------------------------------------- #

def test_one_snapshot_per_response(_isolated, monkeypatch, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick:
    every route answers with A's folder and A's data, and a sample that
    exists only in B is 404."""
    watched = scale_watchlist(3)
    a = write_results_tree(tmp_path / "a", ["barcode01", "barcode02"], 200,
                           20, 5, watched=watched)
    b = write_results_tree(tmp_path / "b", ["barcode01", "onlyb"], 60, 6, 3,
                           seed=99)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(a)
    session = client.app.state.config_service
    card = _first_card(client)
    paths = ["/dashboard", "/samples/barcode01/dashboard",
             "/dashboard/samples", "/run/notices",
             _report_path("alerts", card["taxid"])]
    before = {p: _get(client, p) for p in paths}
    assert before["/dashboard"]["results_dir"] == str(a)
    session.adopt_launch({"results_output_directory": str(b)})
    after = {p: _get(client, p) for p in paths}
    for p in paths:
        assert after[p]["results_dir"] == str(a), p
        assert after[p]["epoch"] == before[p]["epoch"], p
    assert after["/dashboard"]["view"] == before["/dashboard"]["view"]
    assert after["/dashboard/samples"]["rows"] == \
        before["/dashboard/samples"]["rows"]
    assert after["/run/notices"]["groups"] == before["/run/notices"]["groups"]
    for key in ("reads", "samples", "name"):
        assert after[paths[-1]]["report"][key] == \
            before[paths[-1]]["report"][key]
    assert client.get("/api/v1/samples/onlyb/dashboard").status_code == 404
    assert client.get(f"/api/v1/alerts/{card['taxid']}/report",
                      params={"sample": "onlyb"}).status_code == 404


def test_routes_add_nothing_to_the_tick(tree_client):
    """A real tick over a tree with data calls none of the routes' view
    builders. Recording mocks: the hub catches Exception, so a patch that
    raises could not fail this test."""
    _client, hub, _ = tree_client
    names = [
        "nanometa_live.viewmodels.dashboard.gather_dashboard",
        "nanometa_live.viewmodels.dashboard.build_sample_table",
        "nanometa_live.viewmodels.dashboard.gather_sample_table",
        "nanometa_live.viewmodels.notices.gather_notices",
        "nanometa_live.viewmodels.pathogen_report.gather_pathogen_report",
        "nanometa_live.api.dashboard.gather_dashboard",
        "nanometa_live.api.dashboard.gather_sample_table",
        "nanometa_live.api.dashboard.gather_notices",
        "nanometa_live.api.dashboard.gather_pathogen_report",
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


def test_the_hub_module_does_not_import_the_dashboard_routes():
    code = ("import sys, nanometa_live.api.hub; "
            "print('nanometa_live.api.dashboard' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["False"]


#: Fields a response carries beside the view, under another name: the entry
#: the report is of is ``PathogenReportResponse.entry``.
_BESIDE_THE_VIEW = {"PathogenReport": {"identity"}}


@pytest.mark.parametrize("module, dc_name, model_name", [
    ("dashboard", "DashboardView", "DashboardViewModel"),
    ("dashboard", "QualityCard", "QualityCardView"),
    ("dashboard", "SampleTableRow", "SampleTableRowView"),
    ("notices", "Notice", "NoticeView"),
    ("notices", "NoticeGroup", "NoticeGroupView"),
    ("pathogen_report", "PathogenReport", "PathogenReportView"),
    ("pathogen_report", "ReferenceLink", "ReferenceLinkView"),
    ("pathogen_report", "ReportSample", "ReportSampleView"),
    ("alerts", "ValidationBadgeText", "ReportValidationView")])
def test_models_carry_exactly_the_dataclass_fields(module, dc_name,
                                                   model_name):
    import importlib
    from nanometa_live.api import models
    vm = importlib.import_module(f"nanometa_live.viewmodels.{module}")
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    beside = _BESIDE_THE_VIEW.get(dc_name, set())
    assert beside <= dc_fields
    joined = {f for f in getattr(models, model_name).model_fields
              if model_name == "SampleTableRowView" and f.startswith("alert_")}
    assert dc_fields - beside == set(
        getattr(models, model_name).model_fields) - joined


def test_the_same_failure_is_logged_once(tree_client, caplog):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.dashboard.gather_dashboard",
               side_effect=RuntimeError("same")), \
            caplog.at_level("WARNING", logger="nanometa_live.api.dashboard"):
        for _ in range(3):
            client.get("/api/v1/dashboard")
    assert len([x for x in caplog.records if "same" in x.getMessage()]) == 1


# --------------------------------------------------------------------------- #
# A grafted organism on a GTDB profile; fork entries
# --------------------------------------------------------------------------- #

def _world_client(results):
    return _build(results, min_reads_for_validation=10)[0]


def test_a_grafted_organism_opened_three_ways(world, more_trees):
    """B. anthracis on the grafted node 4005020 of a GTDB database, beside
    a row that collides with its NCBI taxid 1392: the alert card, the
    watched card and the row all open the entry's report with the grafted
    row's 600 reads, and the colliding row is its own organism."""
    client = _world_client(world("graft_coll", "gtdb"))
    card = _first_card(client)
    assert (card["name"], card["reads"]) == ("Bacillus anthracis", 600)
    view = _get(client, "/organisms")["view"]
    watched = next(w for w in view["watched"]
                   if w["name"] == "Bacillus anthracis")
    opened = [
        _get(client, _report_path("alerts", card["report_key"])),
        _get(client, _report_path("watched", watched["entry_key"])),
        _get(client, _report_path("organisms", 4005020)),
    ]
    for body in opened:
        r = body["report"]
        assert (r["state"], r["name"], r["reads"]) == (
            "pathogen", "Bacillus anthracis", 600), body["opened_from"]
        assert [(s["name"], s["reads"]) for s in r["samples"]] == [
            ("barcode01", 600)]
    assert [b["opened_from"] for b in opened] == ["alert", "watched",
                                                   "organism"]
    other = _get(client, _report_path("organisms", 1392))["report"]
    assert (other["state"], other["name"], other["reads"]) == (
        "not_watched", "Gtdbus otherus", 40)


def test_each_fork_entry_is_opened_by_its_key(world, monkeypatch):
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.test_pathogen_report_counted_row import FORK_ENTRIES, FORKS
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES, "forks": FORKS})
    results = world("forks", "gtdb")
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(FORK_ENTRIES))
    client = _world_client(results)
    watched = {w["name"]: w for w in _get(client, "/organisms")["view"][
        "watched"]}
    expected = {"Escherichia coli": 100, "Escherichia coli_E": None,
                "Escherichia coli_F": 11}
    for name, reads in expected.items():
        body = _get(client, _report_path("watched",
                                         watched[name]["entry_key"]))
        assert body["report"]["reads"] == reads, name


# --------------------------------------------------------------------------- #
# Payload budgets at 96 samples and 129 watched hits
# --------------------------------------------------------------------------- #

def test_payload_budgets_at_96(_isolated, monkeypatch, tmp_path):
    watched = scale_watchlist(129)
    samples = [f"barcode{j:02d}" for j in range(1, 97)]
    results = write_results_tree(tmp_path / "big", samples, 150, 20, 5,
                                 watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(results, negative_control_samples=["barcode96"],
                          min_reads_for_validation=10)
    card = _first_card(client)
    budgets = {"/dashboard/samples": 64_000,
               _report_path("alerts", card["taxid"]): 32_000,
               "/run/notices": 16_000}
    sizes = {}
    for path, budget in budgets.items():
        r = client.get(f"/api/v1{path}")
        assert r.status_code == 200, path
        sizes[path] = len(r.content)
    assert len(client.get("/api/v1/dashboard/samples").json()["rows"]) == 96
    report = client.get(f"/api/v1{_report_path('alerts', card['taxid'])}"
                        ).json()["report"]
    assert len(report["samples"]) == 96
    assert all(sizes[p] <= b for p, b in budgets.items()), sizes
    # The pathogen group holds the alert panel's cap of notices, in threat
    # order, and states how many it hides; the count covers every notice.
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    from nanometa_live.viewmodels.notices import LEVEL_ORDER
    notices = client.get("/api/v1/run/notices").json()
    pathogen = next(g for g in notices["groups"] if g["kind"] == "pathogen")
    assert len(pathogen["notices"]) == ALERT_PANEL_CARD_CAP == 30
    assert pathogen["hidden_count"] == 99
    assert pathogen["hidden_text"].startswith(
        "...and 99 more watched organisms above threshold (")
    levels = [LEVEL_ORDER[n["level"]] for n in pathogen["notices"]]
    assert levels == sorted(levels)
    assert notices["count"] == 129 + sum(
        len(g["notices"]) for g in notices["groups"] if g["kind"] != "pathogen")


def test_concurrent_identical_failures_are_logged_once(caplog):
    """The dedup's check and add are one step: a set whose membership test
    answers and then lingers lets every thread pass the check before any
    adds, without the lock."""
    import threading
    from nanometa_live.api import dashboard as api_dashboard

    class SlowSet(set):
        def __contains__(self, item):
            found = set.__contains__(self, item)
            time.sleep(0.05)
            return found

    barrier = threading.Barrier(4)

    def fail():
        barrier.wait()
        api_dashboard._log_failure("Dashboard", RuntimeError("together"))

    with patch.object(api_dashboard, "_logged_failures", SlowSet()), \
            caplog.at_level("WARNING", logger="nanometa_live.api.dashboard"):
        threads = [threading.Thread(target=fail) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert len([r for r in caplog.records
                if "together" in r.getMessage()]) == 1


def test_the_capped_pathogen_notices_are_in_threat_order(_isolated,
                                                         monkeypatch,
                                                         tmp_path):
    """34 hits whose threat levels cycle critical, high, moderate, low.
    High and moderate notices share the level "warning", so a list kept in
    the hits' own order would interleave them; the 30 listed run critical,
    high, moderate, low, and the 4 hidden are the last low ones."""
    watched = scale_watchlist(34)
    results = write_results_tree(tmp_path / "t", ["barcode01"], 60, 8, 3,
                                 watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(results, min_reads_for_validation=10)
    groups = _get(client, "/run/notices")["groups"]
    pathogen = next(g for g in groups if g["kind"] == "pathogen")
    rank = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
    threat = {w.name: rank[w.threat_level] for w in watched}
    ranks = [threat[n["subject"]] for n in pathogen["notices"]]
    assert len(ranks) == 30 and pathogen["hidden_count"] == 4
    assert ranks == sorted(ranks), ranks
    assert (ranks.count(1), ranks.count(2), ranks.count(3)) == (9, 8, 4), ranks


def test_a_report_carries_the_read_support_explanation(tree_client):
    """The dialog's Read support label carries the explanation of the bands
    as its title, as Dash's does; the words are Python's, sent with every
    report, the error report included."""
    from nanometa_live.core.utils.read_support import READ_SUPPORT_TOOLTIP
    client, _hub, _ = tree_client
    card = _first_card(client)
    report = _get(client, _report_path("alerts", card["taxid"]))["report"]
    assert report["read_support_tooltip"] == READ_SUPPORT_TOOLTIP
    with patch("nanometa_live.api.dashboard.gather_pathogen_report",
               side_effect=RuntimeError("boom")):
        failed = _get(client, _report_path("alerts", card["taxid"]))["report"]
    assert failed["read_support_tooltip"] == READ_SUPPORT_TOOLTIP


def test_the_table_and_the_sample_list_state_each_samples_alerts(tree_client):
    """The same samples as the alert cards name, and not in the memo's rows:
    a watchlist change moves no epoch."""
    client, hub, _results = tree_client
    cards = hub.snapshot().alerts.cards
    assert cards
    carried = {}
    for card in cards:
        for s in card.samples:
            carried.setdefault(s.sample, set()).add(card.name)
    rows = {r["sample"]: r for r in _get(client, "/dashboard/samples")["rows"]}
    listed = {s["name"]: s for s in _get(client, "/samples")["samples"]}
    for sample, names in carried.items():
        row = rows[sample]
        assert row["alert_count"] == len(names)
        assert all(n in row["alert_detail"] for n in names)
        assert row["alert_tone"] in ("danger", "caution")
        assert listed[sample]["alert_count"] == len(names)
        assert listed[sample]["alert_tone"] == row["alert_tone"]
