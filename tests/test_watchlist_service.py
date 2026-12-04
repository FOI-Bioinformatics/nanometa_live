"""The watchlist service (plan 4d, Task 3; design decisions 1 to 5, 8b, 9).

One service per process changes the watchlist: each operation is applied to
the project's state file under its lock and then loaded into the manager.
These tests use a project with its own watchlist files, so they do not
depend on the built-in lists.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
import yaml

from nanometa_live.core.watchlist import service as svc
from nanometa_live.core.watchlist.service import (
    WatchlistService,
    get_watchlist_service,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import (
    EntryRef,
    StateWriteError,
    WatchlistState,
    read_state,
    stable_entry_id,
)
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    _get_watchlist_loader,
    reset_watchlist_manager,
)

pytestmark = pytest.mark.unit

ALPHA = {
    "version": "2.0",
    "metadata": {"name": "Alpha list"},
    "pathogens": [
        {"name": "Escherichia coli", "taxid_ncbi": 562, "db_taxid": 4000001,
         "threat_level": "moderate", "alert_threshold": 20},
        {"name": "Escherichia coli_E", "taxid_ncbi": 562, "db_taxid": 4000002,
         "threat_level": "moderate", "alert_threshold": 20},
        {"name": "Escherichia coli_F", "taxid_ncbi": 562, "db_taxid": 4000003,
         "threat_level": "high", "alert_threshold": 20},
        {"name": "Francisella tularensis", "taxid_ncbi": 263,
         "threat_level": "critical", "alert_threshold": 10, "bsl_level": 3},
    ],
}
BETA = {
    "version": "2.0",
    "metadata": {"name": "Beta list"},
    "pathogens": [
        {"name": "Escherichia coli_F", "taxid_ncbi": 562, "db_taxid": 4000003,
         "threat_level": "high", "alert_threshold": 20},
        {"name": "Escherichia coli", "taxid_ncbi": 562, "db_taxid": 4000001,
         "threat_level": "moderate", "alert_threshold": 20},
        {"name": "Bacillus anthracis", "taxid_ncbi": 1392,
         "threat_level": "critical", "alert_threshold": 5},
    ],
}
GAMMA = {
    "version": "2.0",
    "metadata": {"name": "Gamma list"},
    "pathogens": [
        # An organism no built-in list holds, so a record of it is not
        # dormant behind a built-in list that is switched off.
        {"name": "Examplea fictiva", "taxid_ncbi": 999_991,
         "threat_level": "critical", "alert_threshold": 5},
    ],
}

E_COLI_F = stable_entry_id(562, 4000003, "Escherichia coli_F")
E_COLI = stable_entry_id(562, 4000001, "Escherichia coli")
E_COLI_E = stable_entry_id(562, 4000002, "Escherichia coli_E")
TULARENSIS = stable_entry_id(263, None, "Francisella tularensis")
PESTIS = stable_entry_id(999_991, None, "Examplea fictiva")


def _write_list(folder: Path, list_id: str, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{list_id}.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    _write_list(project / "watchlists", "alpha", ALPHA)
    _write_list(project / "watchlists", "beta", BETA)
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    yield project
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


def _config(project: Path, watchlist=None) -> dict:
    config = {"project_dir": str(project), "data_dir": str(project.parent / "data")}
    if watchlist is not None:
        config["watchlist"] = watchlist
    return config


def _service(project: Path, watchlist=None, **kwargs):
    service = WatchlistService(manager=WatchlistManager(), **kwargs)
    note = service.boot(_config(project, watchlist))
    return service, note


def _state_path(project: Path) -> Path:
    return project / ".nanometa" / "watchlist_state.yaml"


def _active_ids(service) -> set:
    from nanometa_live.core.watchlist.watchlist_manager import entry_ref
    return {entry_ref(e).id for e in service.manager.get_active_entries().values()}


def _entry(service, entry_id):
    key = service.key_of(entry_id)
    assert key is not None, entry_id
    return service.manager.get_all_entries()[key]


# ---------------------------------------------------------------------------
# Boot
# ---------------------------------------------------------------------------


def test_first_boot_seeds_from_the_configuration_and_writes_the_file(project):
    service, note = _service(project, {"enabled": True, "builtin": ["alpha"]})
    assert note.source == "seeded"
    read = read_state(_state_path(project), svc.datetime.now())
    assert read.source == "file"
    assert read.state.enabled_lists == ["alpha"]
    assert TULARENSIS in _active_ids(service)
    assert service.manager._loaded


def test_a_later_boot_uses_the_file_and_ignores_the_configuration(project):
    first, _ = _service(project, {"enabled": True, "builtin": ["alpha"]})
    assert first.set_list_enabled("beta", True).ok
    second, note = _service(project, {"enabled": True, "builtin": []})
    assert note.source == "file"
    assert note.sentence is None
    assert second.state().enabled_lists == ["alpha", "beta"]
    assert stable_entry_id(1392, None, "Bacillus anthracis") in _active_ids(second)


def test_an_empty_configuration_boots_an_empty_watchlist(project):
    service, note = _service(project)
    assert note.source == "empty"
    assert note.sentence is None
    assert service.manager.get_all_entries() == {}
    assert _state_path(project).exists()


# ---------------------------------------------------------------------------
# Persistence across a restart
# ---------------------------------------------------------------------------


def test_everything_survives_a_restart(project):
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    assert service.set_list_enabled("beta", True).ok
    assert service.set_entries_enabled([E_COLI_E], False).ok
    added = service.add_custom({"name": "Coxiella burnetii", "taxid": 777,
                                "threat_level": "high", "alert_threshold": 7})
    assert added.ok, added.sentence
    opened = svc.entry_values(_entry(service, TULARENSIS))
    edited = service.update_entry(
        TULARENSIS, {"alert_threshold": 3, "notes": "watched closely"}, opened)
    assert edited.ok, edited.sentence
    verified = service.apply_verification([{
        "taxid": 1392, "name": "Bacillus anthracis", "validated": True,
        "validation_date": "2026-12-03T10:00:00",
        "ncbi_link": "https://www.ncbi.nlm.nih.gov/taxonomy/1392"}])
    assert verified.ok, verified.sentence

    reset_watchlist_manager()
    again, note = _service(project, {"enabled": True, "builtin": ["clinical_pathogens"]})
    assert note.source == "file"
    assert again.state().enabled_lists == ["alpha", "beta"]
    active = _active_ids(again)
    assert E_COLI_E not in active and E_COLI in active and E_COLI_F in active
    coxiella = _entry(again, stable_entry_id(777, None, "Coxiella burnetii"))
    assert coxiella.enabled and coxiella.alert_threshold == 7
    assert coxiella.threat_level.value == "high"
    tularensis = _entry(again, TULARENSIS)
    assert tularensis.alert_threshold == 3
    assert tularensis.notes == "watched closely"
    assert tularensis.user_override
    anthracis = _entry(again, stable_entry_id(1392, None, "Bacillus anthracis"))
    assert anthracis.validated
    assert anthracis.ncbi_link == "https://www.ncbi.nlm.nih.gov/taxonomy/1392"


def test_a_fork_pair_keeps_its_choice_when_lists_load_in_another_order(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("beta", True)
    assert service.set_entries_enabled([E_COLI_F], False).ok
    assert _active_ids(service) >= {E_COLI, E_COLI_E}
    assert E_COLI_F not in _active_ids(service)
    # Switch alpha off and on: beta now loads first, so the storage keys of
    # the fork pair move.
    keys_before = dict(service.manager.entry_ids())
    service.set_list_enabled("alpha", False)
    service.set_list_enabled("alpha", True)
    assert service.state().enabled_lists == ["beta", "alpha"]
    assert dict(service.manager.entry_ids()) != keys_before
    for current in (service, _service(project)[0]):
        active = _active_ids(current)
        assert E_COLI_F not in active
        assert E_COLI in active and E_COLI_E in active
        assert not _entry(current, E_COLI_F).enabled


def test_a_record_for_a_removed_list_is_kept_and_stated(project):
    _write_list(project / "watchlists", "gamma", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("gamma", True)
    service.set_entries_enabled([PESTIS], False)
    opened = svc.entry_values(_entry(service, PESTIS))
    assert service.update_entry(PESTIS, {"alert_threshold": 2}, opened).ok
    before = {k: (e.enabled, e.alert_threshold)
              for k, e in service.manager.get_all_entries().items()}

    (project / "watchlists" / "gamma.yaml").unlink()
    _get_watchlist_loader().invalidate_cache()
    reset_watchlist_manager()
    again, note = _service(project)
    assert [ref.id for ref in note.unresolved] == [PESTIS]
    assert note.missing_lists == ["gamma"]
    assert "Examplea fictiva" in note.sentence and "gamma" in note.sentence
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert PESTIS in {ref.id for ref in state.disabled}
    assert PESTIS in {EntryRef(r["taxid"], r["db_taxid"], r["name"]).id
                      for r in state.overrides}
    after = {k: (e.enabled, e.alert_threshold)
             for k, e in again.manager.get_all_entries().items()}
    assert after == {k: v for k, v in before.items() if k != 999_991}


def test_a_record_of_a_list_switched_off_is_not_stated(project):
    service, _ = _service(project)
    service.set_list_enabled("beta", True)
    anthracis = stable_entry_id(1392, None, "Bacillus anthracis")
    service.set_entries_enabled([anthracis], False)
    service.set_list_enabled("beta", False)
    _, note = _service(project)
    assert note.unresolved == [] and note.sentence is None
    third, _ = _service(project)
    third.set_list_enabled("beta", True)
    assert not _entry(third, anthracis).enabled


def test_a_custom_species_with_only_a_db_taxid_or_only_a_name_survives_and_is_addressable(project):
    service, _ = _service(project)
    assert service.add_custom({"name": "Grafted organism", "db_taxid": 4005020}).ok
    assert service.add_custom({"name": "Nameless sample organism"}).ok
    grafted = stable_entry_id(None, 4005020, "Grafted organism")
    named = stable_entry_id(None, None, "Nameless sample organism")
    assert service.key_of(grafted) is not None and service.key_of(named) is not None

    again, _ = _service(project)
    for entry_id in (grafted, named):
        entry = _entry(again, entry_id)
        assert entry.enabled
        assert again.entry_id_of(again.key_of(entry_id)) == entry_id
    assert again.set_entries_enabled([grafted], False).ok
    assert again.update_entry(named, {"notes": "edited"},
                              svc.entry_values(_entry(again, named))).ok
    assert _entry(_service(project)[0], named).notes == "edited"
    assert again.remove_custom(grafted).ok
    assert again.remove_custom(named).ok
    final, _ = _service(project)
    assert final.key_of(grafted) is None and final.key_of(named) is None
    state = final.state()
    assert state.custom == [] and state.disabled == []


# ---------------------------------------------------------------------------
# Operations state their result
# ---------------------------------------------------------------------------


def test_an_edit_is_refused_when_the_entry_changed_since_it_was_opened(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    opened = svc.entry_values(_entry(service, TULARENSIS))
    other, _ = _service(project)
    assert other.set_entries_enabled([TULARENSIS], False).ok
    assert other.update_entry(TULARENSIS, {"alert_threshold": 99},
                              svc.entry_values(_entry(other, TULARENSIS))).ok
    version = service.version
    outcome = service.update_entry(TULARENSIS, {"notes": "mine"}, opened)
    assert (outcome.ok, outcome.code) == (False, "changed_since_opened")
    entry = _entry(service, TULARENSIS)
    assert entry.notes == "" and entry.alert_threshold == 99 and not entry.enabled
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert all("notes" not in (r.get("fields") or {}) for r in state.overrides)
    assert service.version != version  # it loaded the other instance's change


def test_an_edit_is_refused_when_the_record_changed_between_reading_and_writing(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    opened = svc.entry_values(_entry(service, TULARENSIS))
    real_refresh = service.refresh_if_changed
    service.refresh_if_changed = lambda: False  # another write lands after the refresh
    other, _ = _service(project)
    other.update_entry(TULARENSIS, {"alert_threshold": 99},
                       svc.entry_values(_entry(other, TULARENSIS)))
    outcome = service.update_entry(TULARENSIS, {"notes": "mine"}, opened)
    service.refresh_if_changed = real_refresh
    assert outcome.code == "changed_since_opened"
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert [r["fields"] for r in state.overrides] == [{"alert_threshold": 99}]


def test_a_change_that_cannot_be_saved_is_not_made(project, monkeypatch):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    active = dict(service.manager.get_active_entries())
    version = service.version
    calls = []
    service.on_change = lambda: calls.append(1)

    def refuse(*_args, **_kwargs):
        raise StateWriteError(OSError(28, "No space left on device"))

    monkeypatch.setattr(svc, "change_state", refuse)
    outcome = service.set_entries_enabled([TULARENSIS], False)
    assert (outcome.ok, outcome.code) == (False, "not_saved")
    assert "OSError" in outcome.sentence
    assert outcome.version == version == service.version
    assert set(service.manager.get_active_entries()) == set(active)
    assert _entry(service, TULARENSIS).enabled
    assert calls == []


def test_toggles_state_their_result(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    for _ in range(2):
        outcome = service.set_entries_enabled([TULARENSIS], False)
        assert outcome.ok
        assert not _entry(service, TULARENSIS).enabled
    assert service.state().disabled.count(EntryRef(263, None, "Francisella tularensis")) == 1
    for _ in range(2):
        assert service.set_list_enabled("beta", True).ok
    assert service.state().enabled_lists == ["alpha", "beta"]


def test_set_all_enabled_acts_on_every_entry_with_one_write(project, monkeypatch):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    writes = []
    real = svc.change_state
    monkeypatch.setattr(svc, "change_state",
                        lambda *a, **k: writes.append(1) or real(*a, **k))
    assert service.set_all_enabled(False).ok
    assert service.manager.get_active_entries() == {}
    assert service.set_all_enabled(True).ok
    assert len(service.manager.get_active_entries()) == 4
    assert writes == [1, 1]


def test_remove_refuses_a_builtin_or_imported_entry(project):
    user_dir = project / ".nanometa" / "watchlists"
    _write_list(user_dir, "uploaded", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    assert service.adopt_imported_list(user_dir / "uploaded.yaml").ok
    for entry_id in (TULARENSIS, PESTIS):
        outcome = service.remove_custom(entry_id)
        assert (outcome.ok, outcome.code) == (False, "not_custom")
        assert service.key_of(entry_id) is not None
    assert service.remove_custom("0" * 20).code == "unknown_entry"


def test_unknown_ids_and_invalid_fields_are_refused(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    assert service.set_list_enabled("nonexistent", True).code == "unknown_list"
    assert service.set_entries_enabled(["f" * 20], False).code == "unknown_entry"
    opened = svc.entry_values(_entry(service, TULARENSIS))
    for fields in ({"alert_threshold": 0}, {"threat_level": "severe"},
                   {"bsl_level": 7}, {"organism_type": "plant"},
                   {"name": "renamed"}, {"enabled": "yes"}):
        outcome = service.update_entry(TULARENSIS, fields, opened)
        assert outcome.code == "invalid", fields
    assert service.add_custom({"name": " "}).code == "invalid"
    assert service.add_custom({"name": "x", "taxid": -5}).code == "invalid"
    duplicate = service.add_custom({"name": "Francisella tularensis", "taxid": 263})
    assert duplicate.code == "invalid"
    assert "already on the watchlist" in duplicate.sentence


def test_delete_list_removes_only_a_custom_list(project):
    user_dir = project / ".nanometa" / "watchlists"
    path = _write_list(user_dir, "uploaded", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    assert service.adopt_imported_list(path).ok
    assert PESTIS in _active_ids(service)
    assert service.delete_list("alpha").code == "builtin_list"
    assert service.delete_list("clinical_pathogens").code == "builtin_list"
    assert service.delete_list("missing").code == "unknown_list"
    assert service.delete_list("uploaded").ok
    assert not path.exists()
    assert "uploaded" not in service.state().enabled_lists
    assert PESTIS not in _active_ids(service)


def test_adopt_state_file_replaces_the_watchlist(project, tmp_path):
    service, _ = _service(project)
    bundle = tmp_path / "bundle_state.yaml"
    bundle.write_text(yaml.safe_dump(WatchlistState(
        enabled_lists=["beta"], disabled=[], custom=[], overrides=[],
        verification=[]).to_yaml()))
    assert service.adopt_state_file(bundle).ok
    assert service.state().enabled_lists == ["beta"]
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: 7\n")
    assert service.adopt_state_file(bad).code == "invalid"
    assert service.state().enabled_lists == ["beta"]


# ---------------------------------------------------------------------------
# Several instances on one project
# ---------------------------------------------------------------------------


def test_another_instance_change_is_kept_and_picked_up(project):
    a, _ = _service(project)
    b, _ = _service(project)
    assert not a.shared_with_another_instance
    assert b.set_list_enabled("beta", True).ok
    assert a.set_list_enabled("alpha", True).ok  # applied to what B wrote
    assert read_state(_state_path(project), svc.datetime.now()).state.enabled_lists == [
        "beta", "alpha"]
    assert a.shared_with_another_instance
    assert b.set_entries_enabled([stable_entry_id(1392, None, "Bacillus anthracis")],
                                 False).ok
    calls = []
    a.on_change = lambda: calls.append(1)
    assert a.refresh_if_changed() is True
    assert stable_entry_id(1392, None, "Bacillus anthracis") not in _active_ids(a)
    assert calls == [1]
    assert a.refresh_if_changed() is False


def test_refresh_without_a_change_is_one_stat_and_no_read(project, monkeypatch):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    old = time.time() - 60
    os.utime(_state_path(project), (old, old))
    service._stamp = svc.file_stamp(_state_path(project))
    reads = []
    monkeypatch.setattr(svc, "read_state",
                        lambda *a, **k: reads.append(1) or read_state(*a, **k))
    assert service.refresh_if_changed() is False
    assert reads == []


def test_a_read_only_service_never_writes(project):
    seed, _ = _service(project)
    seed.set_list_enabled("alpha", True)
    path = _state_path(project)
    before = (path.read_bytes(), os.stat(path).st_mtime_ns)
    service, note = _service(project, read_only=True)
    assert note.source == "file"
    for outcome in (service.set_list_enabled("beta", True),
                    service.set_entries_enabled([TULARENSIS], False),
                    service.add_custom({"name": "Coxiella burnetii", "taxid": 777})):
        assert outcome.ok, outcome.sentence
    assert stable_entry_id(1392, None, "Bacillus anthracis") in _active_ids(service)
    assert TULARENSIS not in _active_ids(service)
    assert (path.read_bytes(), os.stat(path).st_mtime_ns) == before


def test_a_read_only_service_on_a_new_project_writes_no_file(project):
    service, note = _service(project, {"enabled": True, "builtin": ["alpha"]},
                             read_only=True)
    assert note.source == "seeded"
    assert TULARENSIS in _active_ids(service)
    assert not _state_path(project).exists()


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------


def test_an_unreadable_file_recovers_from_the_previous_copy_and_says_so(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("beta", True)
    _state_path(project).write_text("::: not yaml :::\n  - [")
    again, note = _service(project)
    assert note.source == "previous"
    assert note.recovered_from is not None and note.recovered_from.exists()
    assert note.recovered_from.name in note.sentence
    assert "previous copy" in note.sentence
    assert again.state().enabled_lists == ["alpha"]
    assert again.startup_note is note
    again.dismiss_startup_note()
    assert again.startup_note is None


def test_both_copies_unreadable_seed_from_the_configuration_and_say_so(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("beta", True)
    _state_path(project).write_text("schema: 9\n")
    Path(str(_state_path(project)) + ".previous").write_text("schema: 9\n")
    again, note = _service(project)
    assert note.source == "empty"
    assert "No list is switched on" in note.sentence
    assert again.manager.get_all_entries() == {}


def test_a_file_that_cannot_be_opened_is_never_written_over(project, monkeypatch):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    path = _state_path(project)
    before = path.read_bytes()
    real_open = open

    def guarded(file, *args, **kwargs):
        if str(file) == str(path):
            raise PermissionError(13, "Permission denied")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", guarded)
    again, note = _service(project, {"enabled": True, "builtin": ["beta"]})
    assert note.source == "unreadable"
    assert "PermissionError" in note.sentence
    assert again.state_unreadable
    assert stable_entry_id(1392, None, "Bacillus anthracis") in _active_ids(again)
    outcome = again.set_list_enabled("alpha", True)
    assert outcome.code == "not_saved"
    monkeypatch.setattr("builtins.open", real_open)
    assert path.read_bytes() == before
    assert again.refresh_if_changed() is True
    assert not again.state_unreadable
    assert again.state().enabled_lists == ["alpha"]


# ---------------------------------------------------------------------------
# Notification and the process's service
# ---------------------------------------------------------------------------


def test_on_change_runs_once_per_change_outside_the_lock(project):
    service, _ = _service(project)
    seen = []

    def hook():
        # Neither the service's operation lock nor the manager's lock is held.
        assert service._op_lock.acquire(blocking=False)
        service._op_lock.release()
        assert service.manager._lock.acquire(blocking=False)
        service.manager._lock.release()
        seen.append(service.version)

    service.on_change = hook
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("alpha", True)  # no change: no call
    service.set_entries_enabled([TULARENSIS], False)
    service.update_entry(TULARENSIS, {"notes": "n"},
                         svc.entry_values(_entry(service, TULARENSIS)))
    assert len(seen) == 3
    assert len(set(seen)) == 3


def test_the_version_names_the_process_and_moves_with_each_change(project):
    service, _ = _service(project)
    boot, n = service.version.split("-")
    assert len(boot) == 8 and n == "0"
    service.set_list_enabled("alpha", True)
    assert service.version == f"{boot}-1"
    other, _ = _service(project)
    assert other.version.split("-")[0] != boot


def test_install_registers_and_reset_forgets(project):
    calls = []
    service = install_watchlist_service(_config(project, {"builtin": ["alpha"]}),
                                        on_change=lambda: calls.append(1))
    assert get_watchlist_service() is service
    assert TULARENSIS in _active_ids(service)
    service.set_list_enabled("beta", True)
    assert calls == [1]
    reset_watchlist_service()
    assert get_watchlist_service() is None


def test_concurrent_operations_of_one_process_keep_every_change(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    ids = [E_COLI, E_COLI_E, E_COLI_F, TULARENSIS]
    threads = [threading.Thread(target=service.set_entries_enabled, args=([i], False))
               for i in ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert service.manager.get_active_entries() == {}
    assert len(service.state().disabled) == 4


def test_the_module_imports_no_pydantic_and_no_api():
    import ast

    # The service and the modules it was split into (plan 4d, Task 13b).
    folder = Path(svc.__file__).parent
    sources = [Path(svc.__file__).read_text()] + [
        (folder / name).read_text()
        for name in ("service_outcomes.py", "service_state.py",
                     "service_operations.py", "entry_fields.py")]
    names = set()
    for node in (n for source in sources for n in ast.walk(ast.parse(source))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    assert not any(n.startswith("pydantic") or n.startswith("nanometa_live.api")
                   or n.startswith("nanometa_live.app") for n in names)


def test_the_old_toggle_file_is_never_read(project):
    # Plan 4d, no shim: an entry switched off in watchlist_toggle_state.yaml
    # comes back switched on (screened, the safe direction); the file is
    # left on disk.
    state_dir = project / ".nanometa"
    state_dir.mkdir(parents=True, exist_ok=True)
    old = state_dir / "watchlist_toggle_state.yaml"
    old.write_text("disabled_taxids:\n  - 263\n")
    service, _ = _service(project, {"enabled": True, "builtin": ["alpha"]})
    assert _entry(service, TULARENSIS).enabled
    manager = WatchlistManager()
    manager.load_config(_config(project, {"enabled": True, "builtin": ["alpha"]}))
    assert manager.get_entry_by_taxid(263).enabled
    assert old.read_text() == "disabled_taxids:\n  - 263\n"


def test_the_perf_reset_forgets_the_service_and_a_run_boundary_keeps_it(project):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf.instrument import reset_caches

    service = install_watchlist_service(_config(project))
    clear_all_loader_caches()
    assert get_watchlist_service() is service
    reset_caches()
    assert get_watchlist_service() is None


def test_seeding_keeps_the_configurations_list_order(project):
    service, _ = _service(project, {"enabled": True, "builtin": ["beta", "alpha"]})
    assert service.state().enabled_lists == ["beta", "alpha"]


def test_replacing_an_imported_list_reloads_it_and_moves_the_version(project):
    user_dir = project / ".nanometa" / "watchlists"
    path = _write_list(user_dir, "uploaded", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    assert service.adopt_imported_list(path).ok
    version = service.version
    _write_list(user_dir, "uploaded", {**GAMMA, "pathogens": [
        {"name": "Bacillus anthracis", "taxid_ncbi": 1392}]})
    assert service.adopt_imported_list(path).ok
    assert service.version != version
    active = _active_ids(service)
    assert PESTIS not in active
    assert stable_entry_id(1392, None, "Bacillus anthracis") in active


def test_a_file_corrupted_while_running_is_recovered_and_stated(project):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("beta", True)
    service.dismiss_startup_note()
    _state_path(project).write_text("::: not yaml")
    assert service.refresh_if_changed() is True
    assert service.state().enabled_lists == ["alpha"]
    assert service.startup_note.source == "previous"
    assert "previous copy" in service.startup_note.sentence


def test_an_unexpected_failure_is_an_outcome_not_an_exception(project, monkeypatch):
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)

    def broken(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(service.manager, "entries_by_id", broken)
    outcome = service.set_entries_enabled([TULARENSIS], False)
    assert (outcome.ok, outcome.code) == (False, "not_saved")
    assert "RuntimeError" in outcome.sentence and "boom" not in outcome.sentence


def test_operations_in_several_threads_never_see_a_half_built_watchlist(project):
    # apply_state rebuilds the manager's entries under its lock; an id
    # resolved from a copy taken mid-rebuild answered not_saved (KeyError).
    service, _ = _service(project)
    service.set_list_enabled("alpha", True)
    service.set_list_enabled("beta", True)
    ids = [E_COLI, E_COLI_E, E_COLI_F, TULARENSIS]
    outcomes = []

    def worker(entry_id):
        for i in range(15):
            outcomes.append(service.set_entries_enabled([entry_id], bool(i % 2)))

    threads = [threading.Thread(target=worker, args=(i,)) for i in ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [o.code for o in outcomes if not o.ok] == []
    assert service.state().disabled and len(service.state().disabled) == 4


# ---------------------------------------------------------------------------
# Fix round 1: a record held under another id of the same entry
# ---------------------------------------------------------------------------

# One organism in two lists: an NCBI list without a database taxid and a
# grafted list with one. The merged entry keeps the database taxid of the
# list loaded first, so its stable id depends on the order the lists load.
NCBI_ONLY = {"version": "2.0", "metadata": {"name": "NCBI list"}, "pathogens": [
    {"name": "Bacillus anthracis", "taxid_ncbi": 1392,
     "threat_level": "critical", "alert_threshold": 5,
     "notes": "Spore former.\n"}]}
GRAFTED = {"version": "2.0", "metadata": {"name": "Grafted list"}, "pathogens": [
    {"name": "Bacillus anthracis", "taxid_ncbi": 1392, "db_taxid": 4005020,
     "threat_level": "critical", "alert_threshold": 5}]}


@pytest.fixture
def merged(project):
    _write_list(project / "watchlists", "aaa_ncbi", NCBI_ONLY)
    _write_list(project / "watchlists", "bbb_graft", GRAFTED)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    assert service.set_list_enabled("aaa_ncbi", True).ok
    assert service.set_list_enabled("bbb_graft", True).ok
    return service


def _only(service):
    (entry_id, (_key, entry)), = service.manager.entries_by_id().items()
    return entry_id, entry


def _reorder(service):
    """Switch the first list off and on, so the grafted list loads first and
    the merged entry's stable id moves."""
    before, _ = _only(service)
    assert service.set_list_enabled("aaa_ncbi", False).ok
    assert service.set_list_enabled("aaa_ncbi", True).ok
    after, _ = _only(service)
    assert after != before
    return after


def test_an_entry_disabled_under_another_id_can_be_enabled_again(merged):
    first, _ = _only(merged)
    assert merged.set_entries_enabled([first], False).ok
    current = _reorder(merged)
    assert not _only(merged)[1].enabled
    outcome = merged.set_entries_enabled([current], True)
    assert outcome.ok
    assert _only(merged)[1].enabled
    assert merged.state().disabled == []
    assert _only(_service(merged.path.parent.parent)[0])[1].enabled


def test_enable_all_enables_an_entry_disabled_under_another_id(merged):
    first, _ = _only(merged)
    assert merged.set_entries_enabled([first], False).ok
    _reorder(merged)
    assert merged.set_all_enabled(True).ok
    assert _only(merged)[1].enabled
    assert merged.state().disabled == []


def test_disabling_again_keeps_one_record_of_the_entry(merged):
    first, _ = _only(merged)
    assert merged.set_entries_enabled([first], False).ok
    current = _reorder(merged)
    assert merged.set_entries_enabled([current], False).ok
    assert [r.id for r in merged.state().disabled] == [current]


def test_an_edit_updates_the_record_held_under_another_id(merged):
    first, entry = _only(merged)
    assert merged.update_entry(first, {"alert_threshold": 3},
                               svc.entry_values(entry)).ok
    current = _reorder(merged)
    _, entry = _only(merged)
    assert entry.alert_threshold == 3
    assert merged.update_entry(current, {"alert_threshold": 7},
                               svc.entry_values(entry)).ok
    overrides = merged.state().overrides
    assert len(overrides) == 1
    assert overrides[0]["fields"] == {"alert_threshold": 7}
    assert _only(_service(merged.path.parent.parent)[0])[1].alert_threshold == 7


def test_an_edit_check_sees_a_change_to_the_record_under_another_id(merged):
    first, entry = _only(merged)
    assert merged.update_entry(first, {"alert_threshold": 3},
                               svc.entry_values(entry)).ok
    current = _reorder(merged)
    opened = svc.entry_values(_only(merged)[1])
    merged.refresh_if_changed = lambda: False  # another write lands after the refresh
    other, _ = _service(merged.path.parent.parent)
    assert other.update_entry(current, {"alert_threshold": 9},
                              svc.entry_values(_only(other)[1])).ok
    outcome = merged.update_entry(current, {"notes": "mine"}, opened)
    assert outcome.code == "changed_since_opened"


def test_a_verification_replaces_the_record_held_under_another_id(merged):
    first, _ = _only(merged)
    assert merged.apply_verification([{"entry_id": first, "validated": True,
                                       "validation_date": "2026-12-01"}]).ok
    current = _reorder(merged)
    assert _only(merged)[1].validated
    assert merged.apply_verification([{"entry_id": current, "validated": False,
                                       "validation_date": "2026-12-03"}]).ok
    assert [r["validation_date"] for r in merged.state().verification] == ["2026-12-03"]
    assert not _only(merged)[1].validated


def test_an_entry_whose_notes_end_in_a_newline_can_be_edited(merged):
    entry_id, entry = _only(merged)
    assert entry.notes.endswith("\n")
    outcome = merged.update_entry(entry_id, {"alert_threshold": 4},
                                  svc.entry_values(entry))
    assert outcome.ok, outcome.sentence
    padded = merged.add_custom({"name": "Coxiella burnetii", "taxid": 777})
    assert padded.ok


def test_padded_values_do_not_read_as_a_change(project):
    _write_list(project / "watchlists", "padded", {
        "version": "2.0", "metadata": {"name": "Padded"}, "pathogens": [
            {"name": "Coxiella burnetii", "taxid_ncbi": 777,
             "common_name": " Q fever ", "annotation": "note \n",
             "notes": "Line one.\nLine two.\n"}]})
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    service.set_list_enabled("padded", True)
    entry_id = stable_entry_id(777, None, "Coxiella burnetii")
    entry = _entry(service, entry_id)
    outcome = service.update_entry(entry_id, {"alert_threshold": 4},
                                   svc.entry_values(entry))
    assert outcome.ok, outcome.sentence


def test_a_record_of_a_removed_organism_is_not_applied_to_one_sharing_its_taxid(project):
    # A list held "Bacillus cereus biovar anthracis" at NCBI taxid 1392; it
    # was switched off for screening, edited, and its file then removed.
    # The list entry "Bacillus anthracis" carries the same taxid but is
    # another organism by name: the records must not reach it.
    _write_list(project / "watchlists", "old", {
        "version": "2.0", "metadata": {"name": "Old"}, "pathogens": [
            {"name": "Bacillus cereus biovar anthracis", "taxid_ncbi": 1392,
             "threat_level": "high", "alert_threshold": 50}]})
    _write_list(project / "watchlists", "aaa_ncbi", NCBI_ONLY)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    service.set_list_enabled("old", True)
    old_id = stable_entry_id(1392, None, "Bacillus cereus biovar anthracis")
    assert service.set_entries_enabled([old_id], False).ok
    assert service.update_entry(old_id, {"alert_threshold": 999},
                                svc.entry_values(_entry(service, old_id))).ok
    service.set_list_enabled("old", False)
    (project / "watchlists" / "old.yaml").unlink()
    _get_watchlist_loader().invalidate_cache()
    service.set_list_enabled("aaa_ncbi", True)

    again, note = _service(project)
    entry = _entry(again, stable_entry_id(1392, None, "Bacillus anthracis"))
    assert entry.enabled
    assert entry.alert_threshold == 5
    assert not entry.user_override
    assert old_id in {ref.id for ref in note.unresolved}
    state = again.state()
    assert old_id in {r.id for r in state.disabled}
    assert len(state.overrides) == 1


# ---------------------------------------------------------------------------
# Seeding from a configuration's custom_files (plan 4d Task 4, fix round 1)
# ---------------------------------------------------------------------------


def test_a_seeded_list_outside_the_watchlist_folders_keeps_its_entries(project, tmp_path):
    """A configuration block's ``custom_files`` may name a file outside every
    watchlist folder (the browser rigs do). Seeding records its entries as
    custom species, so they are screened at the first boot and after a
    restart, which no longer reads the block; no list id is recorded that
    discovery cannot find, and no file is copied."""
    outside = _write_list(tmp_path / "elsewhere", "watchlist", GAMMA)
    config = _config(project, {"custom_files": [str(outside)]})
    service = WatchlistService(manager=WatchlistManager())
    note = service.boot(config)
    assert note.missing_lists == []
    assert note.sentence is None, note.sentence
    assert PESTIS in _active_ids(service)
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert state.enabled_lists == []
    assert [d["name"] for d in state.custom] == ["Examplea fictiva"]
    assert not any("watchlist_id" in d or "watchlist_ids" in d for d in state.custom)
    assert not (project / "watchlists" / "watchlist.yaml").exists()

    # A restart: the block is no longer read, the state file holds the entry.
    _get_watchlist_loader().invalidate_cache()
    again = WatchlistService(manager=WatchlistManager())
    again.boot(_config(project))
    assert PESTIS in _active_ids(again)
    # It is a custom species: it can be switched off and removed.
    assert again.set_entries_enabled([PESTIS], False).ok
    assert PESTIS not in _active_ids(again)
    assert again.remove_custom(PESTIS).ok
    assert PESTIS not in {i for i in again.manager.entry_ids()}


def test_a_seeded_list_inside_the_watchlist_folders_stays_a_list(project):
    """A ``custom_files`` entry that discovery finds is recorded as the
    switched-on list, as before."""
    config = _config(project, {"custom_files": [str(project / "watchlists" / "alpha.yaml")]})
    service = WatchlistService(manager=WatchlistManager())
    service.boot(config)
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert state.enabled_lists == ["alpha"]
    assert state.custom == []
    assert TULARENSIS in _active_ids(service)


def test_an_edit_of_an_entry_a_list_also_holds_takes_effect(project):
    """A custom species that a switched-on list also holds is merged from
    both at load, and the merge keeps the list's values: the edit is
    recorded as an override as well, so it takes effect and survives a
    restart (found by a browser check of Dash's edit dialog, plan 4d
    Task 5)."""
    from nanometa_live.core.watchlist.service import entry_values
    _write_list(project / "watchlists", "gamma", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _note = _service(project)
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999_991,
                               "alert_threshold": 50}).ok
    assert service.set_list_enabled("gamma", True).ok
    opened = entry_values(_entry(service, PESTIS))
    outcome = service.update_entry(PESTIS, {"alert_threshold": 37,
                                            "notes": "edited"}, opened)
    assert outcome.ok, outcome.sentence
    assert _entry(service, PESTIS).alert_threshold == 37
    assert _entry(service, PESTIS).notes == "edited"
    again, _note = _service(project)
    assert _entry(again, PESTIS).alert_threshold == 37


def test_removing_a_custom_species_a_list_holds_keeps_the_entrys_records(project):
    """A custom species that a switched-on list also holds stays on the
    watchlist after its custom record is removed: the operator's switch-off
    and edits of the entry are kept, and the sentence says so (review of
    plan 4d Task 5). Dash offers no Remove for it
    (``removable_keys``)."""
    from nanometa_live.core.watchlist.service import entry_values
    _write_list(project / "watchlists", "gamma", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _note = _service(project)
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999_991,
                               "alert_threshold": 50}).ok
    key = service.key_of(PESTIS)
    assert key in service.removable_keys()
    assert service.set_list_enabled("gamma", True).ok
    key = service.key_of(PESTIS)
    assert key in service.custom_keys()
    assert key not in service.removable_keys()
    opened = entry_values(_entry(service, PESTIS))
    assert service.update_entry(PESTIS, {"alert_threshold": 41}, opened).ok
    assert service.set_entries_enabled([PESTIS], False).ok

    outcome = service.remove_custom(PESTIS)
    assert outcome.ok
    assert "gamma" in outcome.sentence and "kept" in outcome.sentence
    entry = _entry(service, PESTIS)
    assert entry.enabled is False
    assert entry.alert_threshold == 41
    state = service.state()
    assert state.custom == []
    assert [r.id for r in state.disabled] == [PESTIS]
    assert state.overrides and state.overrides[0]["fields"]["alert_threshold"] == 41

    # With no list holding it, Remove removes the entry and its records.
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999_991}).ok \
        is False                                    # the list holds it
    assert service.set_list_enabled("gamma", False).ok
    assert service.key_of(PESTIS) is None


def test_switching_off_a_list_no_folder_holds_and_none_is_on_is_refused(project):
    """A list id that is neither a watchlist file of the project nor among
    the switched-on lists is refused, so a request naming any text is not
    answered "x is off." (plan 4d, Task 8). A switched-on list whose file is
    gone can still be switched off."""
    service, _ = _service(project, {"enabled": True, "builtin": ["alpha"]})
    version = service.version
    outcome = service.set_list_enabled("../../etc", False)
    assert (outcome.ok, outcome.code) == (False, "unknown_list")
    assert outcome.sentence == "No watchlist named ../../etc was found."
    assert service.version == version
    assert service.set_list_enabled("beta", True).ok
    (project / "watchlists" / "beta.yaml").unlink()
    _get_watchlist_loader().invalidate_cache()
    assert service.set_list_enabled("beta", False).ok
    assert "beta" not in service.state().enabled_lists
