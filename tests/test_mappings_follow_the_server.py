"""The API server loads the configured database's taxid mappings itself.

Until 2026-12-13 only Dash's polling tick (``initialize_taxid_mappings``)
and the end of a preparation job loaded them. On the Phase 5 rehearsal a
session restarted and used through ``/v2`` alone read "No database scanned"
and "0 species mapped", and its next Start sent entries without a database
taxid under their raw NCBI taxid. The server now loads them when it starts
and after every configuration change, in a thread of its own, and wakes the
hub when they changed.
"""

import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.taxonomy import live_mappings, taxid_mapping


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    live_mappings.forget_loaded_mappings()
    previous = taxid_mapping.get_mapping_collection()
    taxid_mapping.set_mapping_collection(None)
    yield
    from nanometa_live.api.config_service import set_config_service
    set_config_service(None)
    live_mappings.forget_loaded_mappings()
    taxid_mapping.set_mapping_collection(previous)


def _database(tmp_path, name="db", entries=7):
    db = tmp_path / name
    db.mkdir()
    (db / "hash.k2d").write_bytes(name.encode() * 512)
    collection = taxid_mapping.TaxidMappingCollection(
        database_path=str(db),
        database_hash=taxid_mapping.get_database_hash(str(db)))
    collection.total_entries = entries
    collection.save(str(taxid_mapping.get_mapping_cache_path(str(db))))
    return db


def _app(tmp_path, config):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.app.app import create_app
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    dash_app = create_app(config, str(tmp_path), backend)
    return build_asgi_app(dash_app, backend, config)


def _wait_for(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _loaded_entries():
    collection = taxid_mapping.get_mapping_collection()
    return collection.total_entries if collection else None


def test_the_server_loads_the_mappings_when_it_starts(
        tmp_path, sample_config, test_datasets):
    db = _database(tmp_path)
    config = dict(sample_config, kraken_db=str(db))
    with TestClient(_app(tmp_path, config)):
        assert _wait_for(lambda: _loaded_entries() == 7)


def test_a_configuration_change_loads_the_new_databases_mappings(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.api.config_service import get_config_service
    first = _database(tmp_path, "first", entries=7)
    second = _database(tmp_path, "second", entries=11)
    config = dict(sample_config, kraken_db=str(first))
    with TestClient(_app(tmp_path, config)):
        assert _wait_for(lambda: _loaded_entries() == 7)
        service = get_config_service()
        with patch.object(service, "effective_config",
                          return_value=dict(config, kraken_db=str(second))):
            service.on_change()
            assert _wait_for(lambda: _loaded_entries() == 11)


def test_the_load_runs_outside_the_callers_thread_and_wakes_the_hub(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.api.config_service import get_config_service
    from nanometa_live.api.hub import StateHub
    db = _database(tmp_path)
    config = dict(sample_config, kraken_db=str(db))
    asgi = _app(tmp_path, config)
    seen = []
    gate = threading.Event()

    def slow_load(cfg):
        seen.append(threading.current_thread().name)
        gate.wait(5)
        return True

    with patch.object(live_mappings, "load_configured_mappings",
                      side_effect=slow_load), \
            patch.object(StateHub, "wake") as wake:
        started = time.monotonic()
        get_config_service().on_change()
        # The change answers while the load is still waiting.
        assert time.monotonic() - started < 1.0
        gate.set()
        assert _wait_for(lambda: wake.call_count >= 2)
    assert seen and all(name == "nanometa-live-mappings" for name in seen)
    del asgi


def test_a_configuration_without_a_database_loads_nothing(tmp_path):
    assert live_mappings.load_configured_mappings({}) is False
    assert live_mappings.load_configured_mappings(
        {"kraken_db": str(tmp_path / "absent")}) is False
    assert taxid_mapping.get_mapping_collection() is None
