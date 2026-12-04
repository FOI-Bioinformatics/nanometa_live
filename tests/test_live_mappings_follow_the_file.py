"""The process's taxid mapping collection follows the mapping file on disk.

Detection, Start, the exports and every page read one collection per
process (``taxid_mapping.get_mapping_collection``). Scan Database, Run
Preparation and "Regenerate mappings" run in background workers, separate
processes, and write ``<project>/.nanometa/mappings/<db_hash>_mappings.json``
there; the main process loaded the collection once per database path, so
after a scan the app kept the old mappings until a restart or a database
switch. ``initialize_taxid_mappings`` now reloads when the mapping file or
the profile override file changes, and a finished scan reloads at once.
"""

import json
import os
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update

from nanometa_live.app.callbacks import startup
from nanometa_live.core.taxonomy import taxid_mapping
from tests.dash_test_utils import get_callback_fn, make_callback_app


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k" * 1024)
    startup.forget_loaded_mappings()
    previous = taxid_mapping.get_mapping_collection()
    yield db
    startup.forget_loaded_mappings()
    taxid_mapping.set_mapping_collection(previous)


def _write_collection(db, entries):
    collection = taxid_mapping.TaxidMappingCollection(
        database_path=str(db),
        database_hash=taxid_mapping.get_database_hash(str(db)))
    collection.total_entries = entries
    path = taxid_mapping.get_mapping_cache_path(str(db))
    collection.save(str(path))
    return path


def _tick():
    app = make_callback_app(lambda a: startup.register_startup(a, MagicMock()))
    fn = get_callback_fn(app, "taxmap-collection", input_contains="update-interval")
    return lambda config: fn(1, config)


def _bump(path):
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))


def test_a_mapping_file_written_by_a_worker_is_loaded_on_the_next_tick(machine):
    tick = _tick()
    path = _write_collection(machine, 3)
    assert tick({"kraken_db": str(machine)})[0] is not no_update
    assert taxid_mapping.get_mapping_collection().total_entries == 3

    # A scan in a worker process rewrites the file for the same database.
    _write_collection(machine, 7)
    _bump(path)
    assert tick({"kraken_db": str(machine)})[0] is not no_update
    assert taxid_mapping.get_mapping_collection().total_entries == 7


def test_a_tick_with_nothing_changed_loads_nothing(machine):
    tick = _tick()
    _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    with patch.object(taxid_mapping.TaxidMappingCollection, "load") as load:
        assert tick({"kraken_db": str(machine)}) == (no_update,) * 3
    load.assert_not_called()


def test_the_database_hash_is_not_read_again_on_a_quiet_tick(machine):
    tick = _tick()
    _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    with patch.object(taxid_mapping, "get_database_hash") as digest:
        tick({"kraken_db": str(machine)})
    digest.assert_not_called()


def test_a_profile_override_written_later_is_applied(machine):
    from nanometa_live.core.taxonomy.database_profile import override_path
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    tick = _tick()
    _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    first = taxid_mapping.get_mapping_collection()
    db_hash = taxid_mapping.get_database_hash(str(machine))
    override = override_path(db_hash, get_mappings_dir_from_env())
    override.write_text(json.dumps({"taxids_are_ncbi": True}))
    assert tick({"kraken_db": str(machine)})[0] is not no_update
    assert taxid_mapping.get_mapping_collection() is not first


def test_a_file_that_appears_after_the_first_tick_is_loaded(machine):
    tick = _tick()
    assert tick({"kraken_db": str(machine)}) == (no_update,) * 3
    _write_collection(machine, 5)
    assert tick({"kraken_db": str(machine)})[0] is not no_update
    assert taxid_mapping.get_mapping_collection().total_entries == 5


def test_a_finished_scan_loads_the_mappings_at_once(machine, monkeypatch):
    """The scan's completion Store fires a main-process callback that loads
    the file the worker wrote, without waiting for the polling tick (up to
    60 s when nothing runs)."""
    app = make_callback_app(lambda a: startup.register_startup(a, MagicMock()))
    adopt = get_callback_fn(app, "taxmap-rescan-status",
                            input_contains="taxmap-rescan-complete")
    service = MagicMock()
    service.config.return_value = {"kraken_db": str(machine)}
    monkeypatch.setattr(startup, "get_config_service", lambda: service)
    _write_collection(machine, 9)
    adopt("2026-12-04T07:30:00")
    assert taxid_mapping.get_mapping_collection().total_entries == 9


def test_a_scan_without_a_database_says_so():
    """A click on Scan Database with no Kraken2 database set used to end in
    PreventUpdate with only a log line."""
    from nanometa_live.app.tabs.preparation_tab import (
        SCAN_NEEDS_DATABASE,
        register_preparation_callbacks,
    )

    app = make_callback_app(register_preparation_callbacks)
    scan = get_callback_fn(app, "taxmap-rescan-progress-label",
                           input_contains="taxmap-rescan-request")
    outputs = scan(lambda _value: None, 1, {"kraken_db": ""}, 0, [])
    assert outputs[4] == SCAN_NEEDS_DATABASE
    assert "Configuration" in SCAN_NEEDS_DATABASE


def test_a_database_that_cannot_be_loaded_says_so(tmp_path):
    from nanometa_live.app.tabs.preparation_tab import (
        SCAN_LOAD_FAILED,
        register_preparation_callbacks,
    )

    app = make_callback_app(register_preparation_callbacks)
    scan = get_callback_fn(app, "taxmap-rescan-progress-label",
                           input_contains="taxmap-rescan-request")
    with patch.object(taxid_mapping, "get_taxid_mapper") as mapper:
        mapper.return_value.load_database.return_value = False
        outputs = scan(lambda _value: None, 1, {"kraken_db": str(tmp_path)}, 0, [])
    assert outputs[4] == SCAN_LOAD_FAILED
