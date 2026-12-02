"""GET /api/v1/samples: per-sample ``last_data_at`` and ``server_time``."""

import os
import time
from unittest.mock import patch

import pytest

from tests.test_api_organisms import (  # noqa: F401  (fixtures and builders)
    _build, _install_watchlist, _isolated, tree_client)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_memo():
    from nanometa_live.app.utils.freshness import clear_freshness_memo
    clear_freshness_memo()
    yield
    clear_freshness_memo()


def _set_mtime(path, when):
    os.utime(path, (when, when))


def test_samples_carry_last_data_at_and_server_time(tree_client):
    client, _hub, results = tree_client
    t1, t2 = time.time() - 500, time.time() - 20
    _set_mtime(results / "kraken2" / "barcode01.kraken2.report.txt", t1)
    _set_mtime(results / "kraken2" / "barcode02.kraken2.report.txt", t2)
    before = time.time()
    body = client.get("/api/v1/samples").json()
    after = time.time()
    by_name = {s["name"]: s for s in body["samples"]}
    assert by_name["barcode01"]["last_data_at"] == pytest.approx(t1, abs=1e-3)
    assert by_name["barcode02"]["last_data_at"] == pytest.approx(t2, abs=1e-3)
    assert before <= body["server_time"] <= after


def test_a_sample_without_files_has_null(_isolated, monkeypatch, tmp_path):
    from tests.test_api_organisms import _with_failed_sample
    client, _hub = _build(_with_failed_sample(tmp_path / "c"))
    by_name = {s["name"]: s
               for s in client.get("/api/v1/samples").json()["samples"]}
    assert by_name["barcode03"]["last_data_at"] is None
    assert by_name["barcode01"]["last_data_at"] is not None


def test_freshness_is_merged_in_the_request_not_in_the_tick(tree_client):
    client, hub, results = tree_client
    from nanometa_live.app.utils import freshness
    names = ("freshness_map", "freshness_map_for_fingerprint",
             "sample_last_data_ts")
    # A recording mock: the hub catches exceptions, so a raising patch could
    # not fail this test.
    with patch.object(freshness, names[0], wraps=freshness.freshness_map) as a, \
            patch.object(freshness, names[1],
                         wraps=freshness.freshness_map_for_fingerprint) as b, \
            patch.object(freshness, names[2],
                         wraps=freshness.sample_last_data_ts) as c:
        hub.tick()
        assert hub.snapshot().samples
        assert (a.call_count, b.call_count, c.call_count) == (0, 0, 0)
        client.get("/api/v1/samples")
        client.get("/api/v1/samples")
        assert a.call_count == 1  # two requests, one epoch, one scan
        # A change of the tree moves the epoch; the map is computed again.
        report = results / "kraken2" / "barcode01.kraken2.report.txt"
        newer = time.time() - 5
        _set_mtime(report, newer)
        hub.tick()
        body = client.get("/api/v1/samples").json()
        assert a.call_count == 2
    by_name = {s["name"]: s for s in body["samples"]}
    assert by_name["barcode01"]["last_data_at"] == pytest.approx(newer, abs=1e-3)


def test_the_snapshots_sample_objects_are_not_mutated(tree_client):
    client, hub, _ = tree_client
    before = list(hub.snapshot().samples)
    client.get("/api/v1/samples")
    after = hub.snapshot().samples
    assert [s for s in after] == before
    assert all(s.last_data_at is None for s in after)  # still unset


def test_a_folder_switch_never_serves_the_other_folders_map(
        _isolated, monkeypatch, tmp_path):
    from tests.organism_trees import write_results_tree
    a = write_results_tree(tmp_path / "a", ["barcode01"], 50, 5, 3)
    b = write_results_tree(tmp_path / "b", ["barcode01"], 50, 5, 3, seed=9)
    ta, tb = time.time() - 400, time.time() - 40
    _set_mtime(a / "kraken2" / "barcode01.kraken2.report.txt", ta)
    _set_mtime(b / "kraken2" / "barcode01.kraken2.report.txt", tb)
    client, hub = _build(a)
    first = client.get("/api/v1/samples").json()["samples"][0]["last_data_at"]
    client.app.state.config_service.adopt_launch({"main_dir": str(b)})
    hub.tick()
    second = client.get("/api/v1/samples").json()["samples"][0]["last_data_at"]
    assert first == pytest.approx(ta, abs=1e-3)
    assert second == pytest.approx(tb, abs=1e-3)
