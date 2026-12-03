"""The watchlist state file (plan 4d, design decisions 2, 2b and 5).

One YAML file per project holds the watchlist choices; every change takes an
exclusive lock, re-reads the file, applies one change and writes atomically,
keeping the file it replaces as ``.previous``.
"""

from __future__ import annotations

import errno
import multiprocessing
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from nanometa_live.core.watchlist import state_file as sf
from nanometa_live.core.watchlist.state_file import (
    EntryRef,
    StateFileError,
    StateWriteError,
    WatchlistState,
    change_state,
    file_stamp,
    read_state,
    stable_entry_id,
)

NOW = datetime(2026, 12, 3, 14, 5, 9)


def _full_state() -> WatchlistState:
    return WatchlistState(
        enabled_lists=["bioshield_agents", "custom_upload"],
        disabled=[
            EntryRef(taxid=562, db_taxid=4000001, name="Escherichia coli_E"),
            EntryRef(taxid=None, db_taxid=None, name="Unresolved organism"),
        ],
        custom=[
            {
                "taxid": 1392,
                "name": "Bacillus anthracis",
                "common_name": "Anthrax",
                "threat_level": "critical",
                "alert_threshold": 10,
                "bsl_level": "BSL-3",
                "category": "bacteria",
                "notes": "custom",
                "action_required": "Notify",
                "organism_type": "bacteria",
                "annotation": None,
                "source": "custom",
                "enabled": True,
                "validated": False,
                "ncbi_link": None,
                "gtdb_link": None,
                "names_alt": ["B. anthracis"],
                "db_taxid": 4005020,
            }
        ],
        overrides=[
            {
                "taxid": 263,
                "db_taxid": None,
                "name": "Francisella tularensis",
                "fields": {"alert_threshold": 5, "notes": "edited"},
            }
        ],
        verification=[
            {
                "taxid": 263,
                "db_taxid": None,
                "name": "Francisella tularensis",
                "validated": True,
                "validation_date": "2026-12-03T14:00:00",
                "ncbi_link": "https://www.ncbi.nlm.nih.gov/taxonomy/263",
                "gtdb_link": None,
                "gtdb_taxonomy": None,
                "lineage": "Bacteria; Pseudomonadota",
                "api_sciname": "Francisella tularensis",
                "api_commonname": None,
                "api_rank": "species",
            }
        ],
    )


def _add_list(list_id):
    def change(state):
        if state is None:
            state = WatchlistState(
                enabled_lists=[], disabled=[], custom=[], overrides=[], verification=[]
            )
        if list_id not in state.enabled_lists:
            state.enabled_lists.append(list_id)
        return state

    return change


def _worker(path_text: str, prefix: str, count: int) -> None:
    path = Path(path_text)
    for i in range(count):
        change_state(path, _add_list(f"{prefix}_{i}"), NOW)


def test_the_stable_id_ignores_case_and_surrounding_space_and_tells_a_fork_pair_apart():
    ids = {
        stable_entry_id(562, None, "Escherichia coli"),
        stable_entry_id(562, 4000001, "Escherichia coli"),
        stable_entry_id(562, 4000002, "Escherichia coli"),
    }
    assert len(ids) == 3
    assert stable_entry_id(562, None, " Escherichia coli ") == stable_entry_id(
        562, None, "escherichia coli"
    )
    one = stable_entry_id(562, None, "Escherichia coli")
    assert len(one) == 20
    int(one, 16)
    assert EntryRef(taxid=562, db_taxid=None, name="Escherichia coli").id == one


def test_a_round_trip_keeps_every_field(tmp_path):
    state = _full_state()
    data = state.to_yaml()
    assert data["schema"] == 1
    assert WatchlistState.from_yaml(yaml.safe_load(yaml.safe_dump(data))) == state

    path = tmp_path / "watchlist_state.yaml"
    written, stamp = change_state(path, lambda _old: _full_state(), NOW)
    assert written == state
    assert stamp == file_stamp(path)
    got = read_state(path, NOW)
    assert got.source == "file"
    assert got.state == state
    assert got.recovered_from is None
    assert got.stamp == stamp


def test_a_wrong_schema_is_refused():
    good = _full_state().to_yaml()
    with pytest.raises(StateFileError):
        WatchlistState.from_yaml(["not", "a", "mapping"])
    with pytest.raises(StateFileError):
        WatchlistState.from_yaml({**good, "schema": 2})
    with pytest.raises(StateFileError):
        WatchlistState.from_yaml({**good, "enabled_lists": "bioshield_agents"})
    with pytest.raises(StateFileError):
        WatchlistState.from_yaml({**good, "disabled": [{"taxid": "562", "name": "x"}]})
    with pytest.raises(StateFileError):
        WatchlistState.from_yaml({**good, "overrides": [{"name": "x", "fields": 3}]})


def test_a_write_keeps_the_previous_copy(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    first_bytes = path.read_bytes()
    assert not Path(str(path) + ".previous").exists()

    change_state(path, _add_list("second"), NOW)
    previous = Path(str(path) + ".previous")
    assert previous.read_bytes() == first_bytes
    assert read_state(path, NOW).state.enabled_lists == ["first", "second"]
    assert (tmp_path / "watchlist_state.lock").exists()


def test_an_unreadable_file_is_moved_aside_and_the_previous_copy_used(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    change_state(path, _add_list("second"), NOW)
    path.write_text("schema: [unclosed\n  : : garbage")

    got = read_state(path, NOW)
    assert got.source == "previous"
    assert got.state.enabled_lists == ["first"]
    moved = tmp_path / "watchlist_state.yaml.unreadable-2026-12-03_14-05-09"
    assert got.recovered_from == moved
    assert moved.exists()
    assert moved.read_text().startswith("schema: [unclosed")
    assert not path.exists()
    assert got.stamp == file_stamp(Path(str(path) + ".previous"))


def test_a_change_after_a_recovery_starts_from_the_previous_copy(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    change_state(path, _add_list("second"), NOW)
    previous = Path(str(path) + ".previous")
    previous_bytes = previous.read_bytes()
    path.write_text("not: [valid")

    state, _stamp = change_state(path, _add_list("third"), NOW)
    assert state.enabled_lists == ["first", "third"]
    assert (tmp_path / "watchlist_state.yaml.unreadable-2026-12-03_14-05-09").exists()
    # The unreadable file is never copied over the good previous copy.
    assert previous.read_bytes() == previous_bytes


def test_two_recoveries_in_one_second_keep_both_unreadable_files(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    path.write_text("one: [")
    first = read_state(path, NOW)
    path.write_text("two: [")
    second = read_state(path, NOW)
    assert first.recovered_from != second.recovered_from
    assert first.recovered_from.read_text() == "one: ["
    assert second.recovered_from.read_text() == "two: ["


def test_both_copies_unreadable_reads_none(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    path.write_text("schema: 1\nenabled_lists: [")
    Path(str(path) + ".previous").write_text("schema: 99\n")

    got = read_state(path, NOW)
    assert got.source == "none"
    assert got.state is None
    assert got.stamp is None
    assert got.recovered_from is not None and got.recovered_from.exists()


def test_no_file_at_all_reads_none(tmp_path):
    got = read_state(tmp_path / "watchlist_state.yaml", NOW)
    assert got.source == "none"
    assert got.state is None
    assert got.recovered_from is None
    assert got.stamp is None
    assert file_stamp(tmp_path / "watchlist_state.yaml") is None


def test_a_failed_write_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    change_state(path, _add_list("second"), NOW)
    before = path.read_bytes()
    previous = Path(str(path) + ".previous")
    previous_before = previous.read_bytes()
    names_before = sorted(p.name for p in tmp_path.iterdir())

    def refuse(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(sf.os, "replace", refuse)
    with pytest.raises(StateWriteError) as raised:
        change_state(path, _add_list("third"), NOW)
    assert isinstance(raised.value.error, OSError)
    assert raised.value.error.errno == errno.ENOSPC
    assert path.read_bytes() == before
    assert previous.read_bytes() == previous_before
    assert sorted(p.name for p in tmp_path.iterdir()) == names_before


def test_a_failed_temporary_write_leaves_no_file(tmp_path, monkeypatch):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    before = path.read_bytes()
    names_before = sorted(p.name for p in tmp_path.iterdir())

    def refuse(_fd):
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(sf.os, "fsync", refuse)
    with pytest.raises(StateWriteError):
        change_state(path, _add_list("second"), NOW)
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == names_before


def test_two_processes_changing_at_once_keep_both_changes(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    ctx = multiprocessing.get_context("spawn")
    count = 20
    procs = [
        ctx.Process(target=_worker, args=(str(path), prefix, count))
        for prefix in ("alpha", "beta")
    ]
    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join(timeout=60)
        assert proc.exitcode == 0

    got = read_state(path, NOW)
    assert got.source == "file"
    expected = {f"{p}_{i}" for p in ("alpha", "beta") for i in range(count)}
    assert set(got.state.enabled_lists) == expected
    assert len(got.state.enabled_lists) == 2 * count


def test_the_lock_is_released_when_the_change_raises(tmp_path):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    before = path.read_bytes()

    def broken(_state):
        raise RuntimeError("change failed")

    with pytest.raises(RuntimeError):
        change_state(path, broken, NOW)
    assert path.read_bytes() == before

    # Another process can take the lock at once (a held flock would block it).
    ctx = multiprocessing.get_context("spawn")
    proc = ctx.Process(target=_worker, args=(str(path), "after", 1))
    proc.start()
    proc.join(timeout=30)
    assert proc.exitcode == 0
    assert read_state(path, NOW).state.enabled_lists == ["first", "after_0"]


def test_change_receives_none_when_nothing_is_readable(tmp_path):
    seen = []

    def record(state):
        seen.append(state)
        return _add_list("first")(state)

    change_state(tmp_path / "state" / "watchlist_state.yaml", record, NOW)
    assert seen == [None]


def test_the_module_imports_no_pydantic_and_no_api():
    import ast

    tree = ast.parse(Path(sf.__file__).read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    assert not any(n.startswith("pydantic") for n in names)
    assert not any(n.startswith("nanometa_live.api") for n in names)
    assert not any("watchlist_manager" in n for n in names)


def _emfile(*_args, **_kwargs):
    raise OSError(errno.EMFILE, "Too many open files")


def test_a_file_that_cannot_be_opened_is_never_moved_aside_and_no_change_is_lost(
    tmp_path, monkeypatch
):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("a"), NOW)
    change_state(path, _add_list("b"), NOW)
    before = path.read_bytes()
    names_before = sorted(p.name for p in tmp_path.iterdir())

    monkeypatch.setattr(sf, "open", _emfile, raising=False)
    with pytest.raises(sf.StateReadError) as raised:
        read_state(path, NOW)
    assert raised.value.error.errno == errno.EMFILE
    with pytest.raises(StateWriteError) as write_raised:
        change_state(path, _add_list("c"), NOW)
    assert write_raised.value.error.errno == errno.EMFILE
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == names_before

    monkeypatch.undo()
    got = read_state(path, NOW)
    assert got.source == "file"
    assert got.state.enabled_lists == ["a", "b"]


def test_a_previous_copy_that_cannot_be_opened_is_a_read_error(tmp_path, monkeypatch):
    path = tmp_path / "watchlist_state.yaml"
    Path(str(path) + ".previous").write_text("schema: 1\nenabled_lists: [kept]\n")
    real_open = open

    def refuse_previous(file, *args, **kwargs):
        if str(file).endswith(".previous"):
            _emfile()
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(sf, "open", refuse_previous, raising=False)
    with pytest.raises(sf.StateReadError):
        read_state(path, NOW)


def test_without_the_lock_a_read_recovers_nothing(tmp_path, monkeypatch):
    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    change_state(path, _add_list("second"), NOW)
    path.write_text("not: [valid")
    names_before = sorted(p.name for p in tmp_path.iterdir())

    monkeypatch.setattr(sf.os, "open", _emfile)
    got = read_state(path, NOW)
    assert got.source == "previous"
    assert got.state.enabled_lists == ["first"]
    assert got.recovered_from is None
    assert path.read_text() == "not: [valid"
    assert sorted(p.name for p in tmp_path.iterdir()) == names_before

    with pytest.raises(StateWriteError):
        change_state(path, _add_list("third"), NOW)
    assert path.read_text() == "not: [valid"


def test_the_stamp_moves_when_only_the_change_time_moves(tmp_path):
    # A coarse modification clock with a reused inode and an equal size
    # gives two writes one (mtime, size, inode); the change time is part of
    # the stamp so a reader comparing stamps sees the second write. A chmod
    # moves only the change time, which isolates that component.
    import os
    import time

    path = tmp_path / "watchlist_state.yaml"
    change_state(path, _add_list("first"), NOW)
    before = file_stamp(path)
    st = os.stat(path)
    time.sleep(0.01)
    os.chmod(path, 0o600)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    after = file_stamp(path)
    assert before[:3] == after[:3]
    assert before != after
    assert read_state(path, NOW).stamp == after


def test_a_change_callback_is_documented_as_pure():
    # A change callback runs with the project's flock held; flock is per
    # open file description, so a nested read_state/change_state from the
    # callback would wait on its own lock for ever.
    doc = " ".join(change_state.__doc__.split())
    assert "must not call" in doc and "read_state" in doc
