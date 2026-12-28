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
from nanometa_live.core.taxonomy import live_mappings, taxid_mapping
from tests.dash_test_utils import get_callback_fn, make_callback_app


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k" * 1024)
    live_mappings.forget_loaded_mappings()
    previous = taxid_mapping.get_mapping_collection()
    yield db
    live_mappings.forget_loaded_mappings()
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
    return lambda config, db_info=None: fn(1, config, db_info)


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
    assert tick({"kraken_db": str(machine)}) == live_mappings.NO_MAPPINGS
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
    """Scan Database runs the stage "Build taxonomy index" (plan 4e, Task
    6): a database the index cannot be built from is its failed record."""
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks,
    )
    from nanometa_live.core.workflow.preparation_records import (
        INDEX_NOT_BUILT_SENTENCE,
    )

    app = make_callback_app(register_preparation_callbacks)
    scan = get_callback_fn(app, "taxmap-rescan-progress-label",
                           input_contains="taxmap-rescan-request")
    with patch.object(taxid_mapping, "TaxidMapper") as mapper:
        mapper.return_value.load_database.return_value = False
        outputs = scan(lambda _value: None, 1,
                       {"kraken_db": str(tmp_path),
                        "data_dir": str(tmp_path / "data")}, 0, [])
    assert INDEX_NOT_BUILT_SENTENCE in str(outputs[4])
    assert outputs[:4] == (no_update,) * 4


def test_a_reload_keeps_the_scans_coverage_for_the_same_database(machine):
    """An override saved after a scan reloads the collection; the coverage
    panel (organisms not in this database) and the statistics the scan
    computed must survive, because the reload cannot recompute them."""
    from nanometa_live.core.taxonomy.database_profile import override_path
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    tick = _tick()
    _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    db_hash = taxid_mapping.get_database_hash(str(machine))
    scanned = {"hash": db_hash, "stats": {"total": 3},
               "coverage": {"absent": ["Examplea absentia"]}}
    override_path(db_hash, get_mappings_dir_from_env()).write_text(
        json.dumps({"taxids_are_ncbi": True}))
    _collection, info, _when = tick({"kraken_db": str(machine)}, scanned)
    assert info["coverage"] == {"absent": ["Examplea absentia"]}
    assert info["stats"] == {"total": 3}

    # Another database's coverage is not carried over.
    other = dict(scanned, hash="another")
    _bump(taxid_mapping.get_mapping_cache_path(str(machine)))
    _collection, info, _when = tick({"kraken_db": str(machine)}, other)
    assert "coverage" not in info


def test_a_deleted_mapping_file_takes_the_mappings_out_of_use(machine):
    tick = _tick()
    path = _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    assert taxid_mapping.get_mapping_collection() is not None
    path.unlink()
    assert tick({"kraken_db": str(machine)}) == live_mappings.NO_MAPPINGS
    assert taxid_mapping.get_mapping_collection() is None


def test_a_switch_to_a_database_not_scanned_leaves_no_other_mappings(
        machine, tmp_path):
    """Database A's mappings and profile (taxids_are_ncbi) must not stay in
    use for database B: on a GTDB database that trusts raw taxids, which can
    name the wrong organism."""
    tick = _tick()
    _write_collection(machine, 3)
    tick({"kraken_db": str(machine)})
    other = tmp_path / "db_b"
    other.mkdir()
    (other / "hash.k2d").write_bytes(b"b" * 2048)
    assert tick({"kraken_db": str(other)}) == live_mappings.NO_MAPPINGS
    assert taxid_mapping.get_mapping_collection() is None


def test_concurrent_loads_leave_the_newest_file_in_use(machine):
    """Two threads that reach a changed file at once load it once each in
    turn, never an older version after a newer one."""
    import threading

    _write_collection(machine, 3)
    barrier = threading.Barrier(4)
    errors = []

    def run():
        try:
            barrier.wait()
            live_mappings.load_live_mappings(str(machine))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert taxid_mapping.get_mapping_collection().total_entries == 3
    assert live_mappings.load_live_mappings(str(machine)) is None
