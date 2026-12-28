"""The preparation lock and the stage records file."""

import json
import logging
import threading
import multiprocessing
import os
import time

import pytest

from nanometa_live.core.workflow import preparation_state as ps
from nanometa_live.core.workflow.preparation_records import (
    PrepStage, StageRecord, make_record)


def _hold(data_dir, ready, release):
    with ps.preparation_lock(data_dir, "dash", "Download reference genomes"):
        ready.set()
        release.wait(20)


def test_a_second_holder_is_refused_at_once_with_who_holds_it(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    p = ctx.Process(target=_hold, args=(tmp_path, ready, release))
    p.start()
    try:
        assert ready.wait(20)
        assert ps.current_holder(tmp_path) == (
            "dash", "Download reference genomes")
        t = time.monotonic()
        with pytest.raises(ps.PreparationBusy) as e:
            with ps.preparation_lock(tmp_path, "v2", "Verify"):
                pass
        assert time.monotonic() - t < 0.5
        assert e.value.holder == "dash"
        assert "Dash" in e.value.sentence
        assert "Download reference genomes" in e.value.sentence
    finally:
        release.set()
        p.join(20)
    assert ps.current_holder(tmp_path) is None


def test_the_lock_is_released_when_the_block_raises(tmp_path):
    with pytest.raises(RuntimeError):
        with ps.preparation_lock(tmp_path, "cli", "x"):
            raise RuntimeError
    with ps.preparation_lock(tmp_path, "v2", "y"):
        pass


def test_the_lock_is_installation_wide(tmp_path):
    data = tmp_path / "data"
    with ps.preparation_lock(data, "v2", "a"):
        with pytest.raises(ps.PreparationBusy) as e:
            with ps.preparation_lock(data, "dash", "b"):
                pass
        assert e.value.holder == "v2"
        assert "/v2" in e.value.sentence


def _rec(stage, level="done"):
    return make_record(stage, level, "s", ["d"], {"n": 1})


def test_records_survive_a_reread_and_keep_other_stages(tmp_path):
    a, b = _rec(PrepStage.VERIFY_DB), _rec(PrepStage.BUILD_INDEX, "failed")
    ps.write_record(tmp_path, a)
    ps.write_record(tmp_path, b)
    c = _rec(PrepStage.VERIFY_DB, "warnings")
    ps.write_record(tmp_path, c)
    got = ps.read_records(tmp_path)
    assert got == {"verify_db": c, "build_index": b}


def test_an_unreadable_records_file_reads_as_none(tmp_path):
    (tmp_path / ps.RECORDS_NAME).write_text("{not json")
    assert ps.read_records(tmp_path) == {}
    assert ps.read_records(tmp_path / "missing") == {}


def test_one_bad_record_is_skipped_and_the_rest_kept(tmp_path):
    ps.write_record(tmp_path, _rec(PrepStage.VERIFY_DB))
    path = tmp_path / ps.RECORDS_NAME
    data = json.loads(path.read_text())
    data["build_index"] = {"stage": "build_index", "level": "nope"}
    path.write_text(json.dumps(data))
    assert list(ps.read_records(tmp_path)) == ["verify_db"]


def test_a_failed_records_write_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    ps.write_record(tmp_path, _rec(PrepStage.VERIFY_DB))
    before = (tmp_path / ps.RECORDS_NAME).read_text()

    def boom(*a, **k):
        raise OSError("no")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        ps.write_record(tmp_path, _rec(PrepStage.BUILD_INDEX))
    assert (tmp_path / ps.RECORDS_NAME).read_text() == before
    assert [p.name for p in tmp_path.iterdir()] == [ps.RECORDS_NAME]


@pytest.mark.parametrize("field,value", [
    ("details", {"a": 1}), ("details", "abc"), ("details", [1]),
    ("counts", {"a": "x"}), ("counts", []), ("finished_at", 5),
    ("sentence", None), ("level", "bogus"),
    ("stage", ["x"]), ("stage", {}), ("level", ["x"]), ("level", {}),
])
def test_from_dict_raises_value_error_for_any_malformed_field(field, value):
    d = _rec(PrepStage.VERIFY_DB).to_dict()
    d[field] = value
    with pytest.raises(ValueError):
        StageRecord.from_dict(d)


def test_make_record_rejects_an_unknown_level():
    with pytest.raises(ValueError):
        make_record(PrepStage.VERIFY_DB, "bogus", "s")


def test_a_stale_record_with_no_flock_held_reads_none(tmp_path):
    (tmp_path / ps.LOCK_NAME).write_text(
        json.dumps({"holder": "dash", "what": "x", "pid": 1}))
    assert ps.current_holder(tmp_path) is None


def test_probing_never_causes_a_refusal_of_a_real_start(tmp_path):
    stop = threading.Event()

    def probe():
        while not stop.is_set():
            ps.current_holder(tmp_path)
    ps.current_holder(tmp_path)
    t = threading.Thread(target=probe)
    t.start()
    refused = 0
    try:
        for _ in range(3000):
            try:
                with ps.preparation_lock(tmp_path, "v2", "a"):
                    pass
            except ps.PreparationBusy:
                refused += 1
    finally:
        stop.set()
        t.join()
    assert refused == 0


def test_an_empty_record_while_flock_is_held_is_retried(tmp_path, monkeypatch):
    import fcntl
    real = fcntl.flock
    calls = []

    def flaky(fd, op):
        if op & fcntl.LOCK_NB and not calls:
            calls.append(1)
            raise BlockingIOError
        return real(fd, op)
    monkeypatch.setattr(ps.fcntl, "flock", flaky)
    with ps.preparation_lock(tmp_path, "v2", "a"):
        pass


def test_one_damaged_stage_record_is_skipped_never_a_type_error(tmp_path):
    ps.write_record(tmp_path, _rec(PrepStage.VERIFY_DB))
    path = tmp_path / ps.RECORDS_NAME
    data = json.loads(path.read_text())
    data["a"] = {"stage": ["x"], "level": "done"}
    data["b"] = {"stage": "build_index", "level": {}}
    path.write_text(json.dumps(data))
    assert list(ps.read_records(tmp_path)) == ["verify_db"]


def test_a_damaged_file_is_logged_once_per_version(tmp_path, caplog):
    path = tmp_path / ps.RECORDS_NAME
    path.write_text("{bad")
    with caplog.at_level(logging.WARNING):
        ps.read_records(tmp_path)
        ps.read_records(tmp_path)
    assert len(caplog.records) == 1
    path.write_text("{bad again, longer")
    with caplog.at_level(logging.WARNING):
        ps.read_records(tmp_path)
    assert len(caplog.records) == 2


def test_a_damaged_record_is_logged_once_per_version(tmp_path, caplog):
    path = tmp_path / ps.RECORDS_NAME
    path.write_text(json.dumps({"a": {"stage": "zzz"}}))
    with caplog.at_level(logging.WARNING):
        ps.read_records(tmp_path)
        ps.read_records(tmp_path)
    assert len(caplog.records) == 1


def _dead_pid() -> int:
    import subprocess
    import sys
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_a_record_left_by_a_cancelled_holder_does_not_refuse_a_start(tmp_path):
    """A Dash Cancel kills its worker and leaves the worker's record in the
    lock file (final review of plan 4e, A-m1). A reader's momentary shared
    probe then made the next start read that dead holder as running; the
    start retries while the record names no live process."""
    import fcntl
    path = tmp_path / ps.LOCK_NAME
    path.write_text(json.dumps({"holder": "dash", "what": "Scan Database",
                                "pid": _dead_pid()}))
    fd = os.open(path, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)   # a reader's probe
    timer = threading.Timer(0.02, lambda: (fcntl.flock(fd, fcntl.LOCK_UN),
                                           os.close(fd)))
    timer.start()
    try:
        with ps.preparation_lock(tmp_path, "v2", "Verify"):
            pass
    finally:
        timer.join()


def test_a_record_of_a_live_holder_is_refused_without_waiting(tmp_path):
    import fcntl
    path = tmp_path / ps.LOCK_NAME
    path.write_text(json.dumps({"holder": "cli", "what": "Run All",
                                "pid": os.getpid()}))
    fd = os.open(path, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    try:
        t = time.monotonic()
        with pytest.raises(ps.PreparationBusy) as e:
            with ps.preparation_lock(tmp_path, "v2", "Verify"):
                pass
        assert time.monotonic() - t < 0.01
        assert e.value.holder == "cli"
    finally:
        os.close(fd)
