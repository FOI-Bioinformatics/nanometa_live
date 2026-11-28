"""GET /api/v1/organisms and GET /api/v1/samples/{sample}/organisms."""

import json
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


def _build(main_dir=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend()
    boot = {"main_dir": str(main_dir)} if main_dir else None
    session = ActiveSession(backend, boot)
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
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples", "elsewhere",
             "barcode01%2F..%2Fbarcode02"]
    with patch("nanometa_live.viewmodels.organisms.load_kraken_data"
               ) as loader:
        for name in names:
            r = client.get(f"/api/v1/samples/{name}/organisms")
            assert r.status_code == 404, name
        assert loader.call_count == 0
    r = client.get("/api/v1/samples/nope/organisms")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_states_are_data_not_errors(_isolated, monkeypatch, tmp_path):
    client, _hub = _build(None)
    r = client.get("/api/v1/organisms")
    assert r.status_code == 200
    v = r.json()["view"]
    assert v["state"] == "no_results" and v["title"] and v["message"]

    results = write_results_tree(tmp_path / "c", ["barcode01"], 50, 5, 3)
    (results / "kraken2" / "barcode09").mkdir()  # a sample without output
    client, _hub = _build(results)
    samples = {s["name"]: s for s in client.get("/api/v1/samples").json()["samples"]}
    empty = [n for n, s in samples.items() if not s["has_output"]]
    if empty:
        v = client.get(f"/api/v1/samples/{empty[0]}/organisms").json()["view"]
        assert v["state"] == "no_output" and v["message"]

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
    _client, hub, _ = tree_client
    with patch("nanometa_live.viewmodels.organisms.gather_organisms",
               side_effect=AssertionError("called from a tick")), \
            patch("nanometa_live.api.organisms.gather_organisms",
                  side_effect=AssertionError("called from a tick")):
        hub.tick()
    import nanometa_live.api.hub as hub_mod
    source = open(hub_mod.__file__).read()
    assert "api.organisms" not in source and "viewmodels.organisms" not in source


def test_payload_budget_at_3100_taxa_and_129_watched(_isolated, monkeypatch,
                                                      tmp_path):
    watched = scale_watchlist(129)
    results = write_results_tree(tmp_path / "big", ["barcode01"], 3100, 400,
                                 60, watched=watched)
    _install_watchlist(monkeypatch, _isolated, watched)
    client, _hub = _build(results)
    r = client.get("/api/v1/samples/barcode01/organisms")
    assert r.status_code == 200
    size = len(r.content)
    parts = {k: len(json.dumps(v)) for k, v in r.json()["view"].items()}
    assert size <= 128_000, (size, sorted(parts.items(), key=lambda kv: -kv[1])[:4])
    assert len(r.json()["view"]["watched"]) == 129
    times = []
    for _ in range(20):
        t = time.perf_counter()
        client.get("/api/v1/samples/barcode01/organisms")
        times.append(time.perf_counter() - t)
    print("payload", size, "median_ms", sorted(times)[10] * 1000, parts)
