"""GET /api/v1/organisms and GET /api/v1/samples/{sample}/organisms."""

import dataclasses
import json
import subprocess
import sys
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.organism_trees import (
    build_watchlist_manager, scale_watchlist, watchlist_entries,
    write_results_tree,
)

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _build(main_dir=None, config=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    boot = {"main_dir": str(main_dir), **(config or {})} if main_dir else None
    session = ConfigService(boot, backend=backend)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub)), hub


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from nanometa_live.core.watchlist import watchlist_manager
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager)

    def _clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()
        reset_watchlist_manager()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    _clear()
    yield watchlist_manager
    _clear()


def _install_watchlist(monkeypatch, wm_module, watched):
    manager = build_watchlist_manager(watchlist_entries(watched))
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)


@pytest.fixture
def tree_client(_isolated, monkeypatch, tmp_path):
    """Two samples of 200 species with 3 watched organisms."""
    watched = scale_watchlist(3)
    results = write_results_tree(tmp_path / "a", ["barcode01", "barcode02"],
                                 200, 20, 5, watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, hub = _build(results)
    return client, hub, results


def test_all_samples_and_one_sample_answer_with_their_own_views(tree_client):
    client, _hub, _ = tree_client
    allv = client.get("/api/v1/organisms")
    one = client.get("/api/v1/samples/barcode01/organisms")
    assert allv.status_code == one.status_code == 200
    a, o = allv.json()["view"], one.json()["view"]
    assert a["sample"] == "All Samples" and o["sample"] == "barcode01"
    assert a["state"] == o["state"] == "ok"
    assert a["total_reads"] > o["total_reads"]
    assert len(o["watched"]) == 3 and o["rows"]


def test_unknown_sample_is_404_and_calls_no_loader(tree_client, tmp_path):
    client, _hub, _ = tree_client
    other = write_results_tree(tmp_path / "b", ["elsewhere"], 50, 5, 3)
    assert other.exists()
    # ".." never reaches the route: the HTTP client resolves it to
    # /api/v1/organisms before sending.
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples", "elsewhere", "BARCODE01",
             "barcode01%2F..%2Fbarcode02"]
    with patch("nanometa_live.viewmodels.organisms.load_kraken_data"
               ) as loader:
        for name in names:
            r = client.get(f"/api/v1/samples/{name}/organisms")
            assert r.status_code == 404, name
        assert loader.call_count == 0
    r = client.get("/api/v1/samples/nope/organisms")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def _with_failed_sample(root):
    """Two samples with reports and barcode03, which the pipeline's manifest
    (canonical/_manifest.json) records as failed: the hub lists it with
    has_output false."""
    results = write_results_tree(root, ["barcode01", "barcode02"], 50, 5, 3)
    canonical = results / "canonical"
    canonical.mkdir()
    (canonical / "_manifest.json").write_text(json.dumps({
        "samples": ["barcode01", "barcode02", "barcode03"],
        "failed_samples": ["barcode03"]}))
    from tests.organism_trees import backdate
    backdate(results)
    return results


def test_states_are_data_not_errors(_isolated, monkeypatch, tmp_path):
    client, _hub = _build(None)
    r = client.get("/api/v1/organisms")
    assert r.status_code == 200
    v = r.json()["view"]
    assert v["state"] == "no_results" and v["title"] and v["message"]

    client, _hub = _build(_with_failed_sample(tmp_path / "c"))
    samples = {s["name"]: s
               for s in client.get("/api/v1/samples").json()["samples"]}
    assert samples["barcode03"]["has_output"] is False
    r = client.get("/api/v1/samples/barcode03/organisms")
    assert r.status_code == 200
    v = r.json()["view"]
    assert v["state"] == "no_output" and v["title"] and v["message"]

    with patch("nanometa_live.viewmodels.organisms.load_kraken_data",
               side_effect=RuntimeError("disk gone")):
        r = client.get("/api/v1/organisms")
    assert r.status_code == 200
    v = r.json()["view"]
    assert v["state"] == "error" and v["title"] and "disk gone" in v["message"]


def test_response_carries_epoch_and_results_dir_of_the_snapshot(tree_client):
    client, hub, _ = tree_client
    body = client.get("/api/v1/organisms").json()
    snap = hub.snapshot()
    assert body["epoch"] == snap.epoch
    assert body["results_dir"] == snap.results_dir


def test_filters_block_states_the_python_defaults_and_limits(tree_client):
    from nanometa_live.viewmodels import organisms as vm
    f = tree_client[0].get("/api/v1/organisms").json()["filters"]
    assert [r["code"] for r in f["ranks_offered"]] == list(
        vm.ORGANISM_RANKS_OFFERED)
    assert {r["code"]: r["label"] for r in f["ranks_offered"]}["S1"] \
        == "Subspecies"
    assert f["default_ranks"] == list(vm.DEFAULT_RANKS)
    assert f["default_min_abundance"] == vm.DEFAULT_MIN_ABUNDANCE
    assert f["min_abundance_max"] == 100.0
    assert (f["default_top"], f["top_min"], f["top_max"], f["card_cap"]) == (
        vm.DEFAULT_TOP, vm.TOP_MIN, vm.TOP_MAX, vm.MAX_VISIBLE_CARDS)
    assert f["no_matches_title"] == vm.NO_MATCHES_TITLE
    assert f["no_matches_message"] == vm.NO_MATCHES_MESSAGE
    # The BLAST legend is built in Python from the badge thresholds; the Dash
    # layout's tooltip ends with the same text.
    from nanometa_live.core.utils.validation_levels import validation_legend
    from nanometa_live.core.utils.validation_levels import (
        validation_label_legend)
    # The React page names the badges by label; Dash's tooltip names colours.
    assert f["validation_legend"] == validation_label_legend()
    assert f["validation_legend"] != validation_legend()
    assert f["no_rows_to_export"] == vm.NO_ROWS_TO_EXPORT


def test_one_load_per_request_and_no_parse_when_warm(tree_client):
    from nanometa_live.core.utils import classification_loaders as cl
    client, _hub, _ = tree_client
    path = "/api/v1/samples/barcode01/organisms"
    assert client.get(path).status_code == 200  # warms the caches
    with patch("nanometa_live.viewmodels.organisms.load_kraken_data",
               wraps=cl.load_kraken_data) as loader, \
            patch.object(cl, "_parse_kraken2_report_uncached",
                         wraps=cl._parse_kraken2_report_uncached) as parse:
        assert client.get(path).status_code == 200
    assert loader.call_count == 1
    assert loader.call_args.args[1] == "barcode01"
    assert parse.call_count == 0


def test_the_hub_tick_is_not_touched(tree_client):
    """A real tick over a tree with data calls neither the gatherer nor the
    view builder. A recording mock is used: the hub catches Exception, so a
    patch that raises could not fail this test."""
    _client, hub, _ = tree_client
    with patch("nanometa_live.viewmodels.organisms.gather_organisms") as g, \
            patch("nanometa_live.api.organisms.gather_organisms") as g2, \
            patch("nanometa_live.viewmodels.organisms.build_organisms_view"
                  ) as b:
        hub.tick()
        assert hub.snapshot().samples
    assert (g.call_count, g2.call_count, b.call_count) == (0, 0, 0)


def test_the_hub_module_does_not_import_the_organisms_route():
    """Import graph of ``api.hub`` in a fresh interpreter. The view model
    itself is imported indirectly (``app/tabs/main_tab.py`` takes a constant
    from it), so only the route module can be required absent; the
    call-count test above is the check on the view model."""
    code = ("import sys, nanometa_live.api.hub; "
            "print('nanometa_live.api.organisms' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["False"]


def test_a_response_is_one_snapshot_when_the_session_moves(
        _isolated, monkeypatch, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick: both
    routes answer with A's folder and A's rows, and a sample that exists only
    in B is 404."""
    watched = scale_watchlist(3)
    a = write_results_tree(tmp_path / "a", ["barcode01", "barcode02"], 200,
                           20, 5, watched=watched)
    b = write_results_tree(tmp_path / "b", ["barcode01", "onlyb"], 60, 6, 3,
                           seed=99)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, hub = _build(a)
    session = client.app.state.config_service
    before_all = client.get("/api/v1/organisms").json()
    before_one = client.get("/api/v1/samples/barcode01/organisms").json()
    assert before_all["results_dir"] == str(a)
    session.adopt_launch({"main_dir": str(b)})
    after_all = client.get("/api/v1/organisms").json()
    after_one = client.get("/api/v1/samples/barcode01/organisms").json()
    assert after_all["results_dir"] == str(a)
    assert after_all["view"]["total_reads"] == before_all["view"]["total_reads"]
    assert after_all["view"]["rows"] == before_all["view"]["rows"]
    assert after_one["view"] == before_one["view"]
    assert client.get("/api/v1/samples/onlyb/organisms").status_code == 404


def test_an_unexpected_failure_is_the_error_state(tree_client, caplog):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=RuntimeError("boom")):
        r = client.get("/api/v1/organisms")
        r2 = client.get("/api/v1/samples/barcode01/organisms")
    for resp, sample in ((r, "All Samples"), (r2, "barcode01")):
        assert resp.status_code == 200
        v = resp.json()["view"]
        assert (v["state"], v["message"], v["sample"]) == (
            "error", "boom", sample)
        assert v["title"] == "Organism data could not be read"
    from nanometa_live.api.models import OrganismsViewModel
    real = OrganismsViewModel.from_view
    calls = []

    def fail_once(view):  # the conversion of the real view fails, not the error's
        calls.append(view.state)
        if len(calls) == 1:
            raise ValueError("bad conversion")
        return real(view)

    with patch("nanometa_live.api.organisms.OrganismsViewModel.from_view",
               side_effect=fail_once):
        r = client.get("/api/v1/organisms")
    assert r.status_code == 200
    assert r.json()["view"]["state"] == "error"
    assert r.json()["view"]["message"] == "bad conversion"
    # an unknown sample stays a 404 even then
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=RuntimeError("boom")):
        assert client.get("/api/v1/samples/nope/organisms").status_code == 404


def test_the_same_failure_is_logged_once(tree_client, caplog):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=RuntimeError("same")), \
            caplog.at_level("WARNING", logger="nanometa_live.api.organisms"):
        for _ in range(3):
            client.get("/api/v1/organisms")
    assert len([x for x in caplog.records if "same" in x.getMessage()]) == 1


@pytest.mark.parametrize("dc_name, model_name", [
    ("OrganismRow", "OrganismRowView"), ("WatchedRow", "WatchedRowView"),
    ("ValidationBadge", "ValidationBadgeView"),
    ("WatchedBanner", "WatchedBannerView"),
    ("OrganismsView", "OrganismsViewModel")])
def test_models_carry_exactly_the_dataclass_fields(dc_name, model_name):
    from nanometa_live.api import models
    from nanometa_live.viewmodels import organisms as vm
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    assert dc_fields == set(getattr(models, model_name).model_fields)


#: The Organisms response at its largest; also of the browser test's server
#: (tests/e2e/test_v2_organisms.py).
PAYLOAD_BUDGET_BYTES = 140_000


def test_payload_budget_at_3100_taxa_and_129_watched(_isolated, monkeypatch,
                                                      tmp_path):
    """The largest view: every watched organism validated by both methods."""
    watched = scale_watchlist(129)
    results = write_results_tree(tmp_path / "big", ["barcode01"], 3100, 400,
                                 60, watched=watched)
    (results / "validation").mkdir()
    (results / "validation" / "validation_results.json").write_text(json.dumps({
        "results": {"barcode01": {str(w.taxid): {
            "taxid": w.taxid, "species": w.name, "validation_method": "blast",
            "kraken_reads": 1000, "blast_hits": 964, "hit_rate": 0.964,
            "avg_identity": 97.0, "validation_status": "confirmed",
            "minimap2_mapped": 981, "minimap2_hit_rate": 0.981,
            "minimap2_identity": 96.0, "minimap2_status": "confirmed",
            "avg_mapq": 59.0} for w in watched}}}))
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(results, config={"blast_validation": True})
    r = client.get("/api/v1/samples/barcode01/organisms")
    assert r.status_code == 200
    size = len(r.content)
    view = r.json()["view"]
    parts = {k: len(json.dumps(v)) for k, v in view.items()}
    assert len(view["watched"]) == 129
    assert all(len(w["validation"]) == 2 for w in view["watched"])
    assert size <= PAYLOAD_BUDGET_BYTES, (size, sorted(parts.items(), key=lambda kv: -kv[1])[:4])


def test_the_all_samples_total_is_the_dashboards_figure(tree_client):
    """ORG-41: the all-samples view states the sequences analysed that the
    Dashboard computes. The API takes the verdict's total from the hub's
    snapshot; Dash takes the status cache's (``_calculate_overall_status``),
    a separate computation; the two pages must agree on one tree."""
    from nanometa_live.app.tabs import main_tab
    from nanometa_live.app.tabs.dashboard_helpers import (
        _calculate_overall_status)
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from tests.test_reports_helpers import _all_text
    client, hub, results = tree_client
    view = client.get("/api/v1/organisms").json()["view"]
    samples = [s.name for s in hub.snapshot().samples]
    status = _calculate_overall_status(str(results), {}, samples, False)
    assert status["total_reads"] > 0
    assert view["total_reads"] == status["total_reads"]
    assert view["organisms_found"] == status["organisms_detected"]
    # The Dash tab, handed the status cache as the Dashboard writes it,
    # shows the API's figure; handed a different cache total it shows that
    # one, so it reads the cache and not a load of its own.
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "organism-cards-container")
    config = {"main_dir": str(results)}
    for cache, shown in ((status, view["total_reads"]),
                         ({"total_reads": 123_457}, 123_457)):
        out = fn({"n": 1}, "fp", 1, None, [], None, None, None, config,
                 {"running": False}, cache, None, None)
        assert f"{shown:,}" in _all_text(out[0])


def test_the_all_samples_total_follows_the_hubs_verdict(_isolated,
                                                        monkeypatch,
                                                        tmp_path):
    """The hub's verdict was computed on a shallow report (6 reads, below
    the floor of 10); the report has since grown and the hub has not ticked
    again. The page states the verdict's total, as the Dashboard does, and
    the depth caveat follows that total."""
    from tests.organism_trees import backdate
    watched = scale_watchlist(2)
    results = tmp_path / "s" / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True)
    report = kraken / "barcode01.kraken2.report.txt"
    report.write_text("16.67\t1\t1\tU\t0\tunclassified\n"
                      "83.33\t5\t5\tR\t1\troot\n")
    backdate(results)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, hub = _build(results)
    hub.tick()
    first = client.get("/api/v1/organisms").json()["view"]
    assert first["total_reads"] == 6 and first["not_detected_caveat"]
    write_results_tree(tmp_path / "s", ["barcode01"], 200, 20, 5)
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()
    view = client.get("/api/v1/organisms").json()["view"]
    assert view["rows"] and view["organisms_found"] > first["organisms_found"]
    assert view["total_reads"] == 6
    assert view["not_detected_caveat"] == first["not_detected_caveat"]


def test_a_manifest_failed_sample_with_a_report_is_shown(_isolated,
                                                         monkeypatch,
                                                         tmp_path):
    """The final review's probe: barcode02 has a report with 3 watched
    organisms, and a leftover manifest (a Continue into a populated folder)
    lists it as failed. The sample list still marks it (``has_output``
    false: the selector's rule, not changed here); the page shows its
    rows, because the files decide and the manifest only predicts."""
    from tests.organism_trees import backdate
    watched = scale_watchlist(3)
    results = write_results_tree(tmp_path / "m", ["barcode01", "barcode02"],
                                 200, 20, 5, watched=watched)
    canonical = results / "canonical"
    canonical.mkdir()
    (canonical / "_manifest.json").write_text(json.dumps({
        "samples": ["barcode01", "barcode02"],
        "failed_samples": ["barcode02"]}))
    backdate(results)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(results)
    samples = {s["name"]: s
               for s in client.get("/api/v1/samples").json()["samples"]}
    assert samples["barcode02"]["has_output"] is False
    v = client.get("/api/v1/samples/barcode02/organisms").json()["view"]
    assert v["state"] == "ok" and v["message"] == ""
    assert v["rows"] and v["total_reads"] > 0
    assert (v["watched_detected"], v["watched_total"]) == (3, 3)
    assert all(w["detected"] for w in v["watched"])


def test_a_failure_without_a_message_is_named_by_its_type(tree_client):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=RuntimeError()):
        v = client.get("/api/v1/organisms").json()["view"]
    assert (v["state"], v["message"]) == ("error", "RuntimeError")
