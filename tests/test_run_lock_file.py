"""The run lock's file is the one its holder has locked (plan 4g, Task 6).

A release removes ``<results folder>/.nanometa.lock``. A start that had opened
the file before and got the flock after held a file nobody else could find: a
third start, and ``analysis_lock_held``, then read the folder as free and two
pipelines wrote it. Each test places the other party's step at the point where
that can happen.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow import run_lock
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.workflow.process_lock import creation_time

pytestmark = pytest.mark.unit

DEAD_PID = 2_147_483_646


@pytest.fixture
def results(tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    return folder


@pytest.fixture
def manager(tmp_path):
    return lambda name: BackendManager(str(tmp_path / name))


def _once(step, real, when=lambda *args: True):
    """``real``, with ``step`` run before its first call that ``when`` picks."""
    ran = []

    def call(*args, **kwargs):
        if not ran and when(*args):
            ran.append(1)
            step()
        return real(*args, **kwargs)

    call.ran = ran
    return call


def _assert_only(holder, results, manager):
    """``holder`` has the folder, and everyone else can tell."""
    path = results / ".nanometa.lock"
    assert os.path.samestat(os.fstat(holder._lock_fd.fileno()), os.stat(path))
    assert json.loads(path.read_text())["data_dir"] == holder.data_dir
    assert run_lock.analysis_lock_held(str(results)) is True
    ok, message = manager("third")._acquire_lock(str(results))
    assert (ok, message.split(".")[0]) == (
        False, "Another pipeline is already running in this directory")
    assert path.exists()


def _taking(_fd, operation):
    return operation & fcntl.LOCK_EX


def test_a_release_between_opening_and_locking(results, manager):
    first, second = manager("a"), manager("b")
    assert first._acquire_lock(str(results))[0]
    flock = _once(first._release_lock, fcntl.flock, _taking)
    with patch.object(run_lock.fcntl, "flock", flock):
        ok, message = second._acquire_lock(str(results))
    assert flock.ran
    assert ok, message
    _assert_only(second, results, manager)
    second._release_lock()
    assert list(results.iterdir()) == []


def test_a_release_while_a_start_retries(results, manager):
    first, second = manager("a"), manager("b")
    assert first._acquire_lock(str(results))[0]
    sleep = _once(first._release_lock, time.sleep)
    with patch.object(run_lock.time, "sleep", sleep):
        ok, message = second._acquire_lock(str(results))
    assert sleep.ran
    assert ok, message
    _assert_only(second, results, manager)


def test_a_release_removes_the_file_before_it_unlocks(results, manager):
    """A start at the moment of the removal does not get a lock whose file
    is then removed."""
    first, second = manager("a"), manager("b")
    assert first._acquire_lock(str(results))[0]
    taken = []
    remove = _once(
        lambda: taken.append(second._acquire_lock(str(results))[0]), os.remove)
    with patch("nanometa_live.core.workflow.backend_manager.os.remove", remove):
        first._release_lock()
    assert taken == [False]
    assert second._acquire_lock(str(results))[0]
    _assert_only(second, results, manager)


def test_a_release_leaves_a_file_that_is_not_its_own(results, manager):
    """The lock file was removed by hand and another start made a new one."""
    first, second = manager("a"), manager("b")
    assert first._acquire_lock(str(results))[0]
    (results / ".nanometa.lock").unlink()
    assert second._acquire_lock(str(results))[0]
    first._release_lock()
    _assert_only(second, results, manager)


def test_a_late_monitor_cannot_release_the_lock_being_taken(results, manager):
    """The previous run's monitor thread releases with its generation while
    the next start of the same application is taking the lock."""
    backend, other = manager("a"), manager("other")
    assert backend._acquire_lock(str(results))[0]
    ended = backend._lock_generation
    backend._release_lock()
    assert other._acquire_lock(str(results))[0]

    def late():
        other._release_lock()
        backend._release_lock(ended)

    for patched in (patch.object(run_lock.time, "sleep", _once(late, time.sleep)),
                    patch.object(run_lock.fcntl, "flock",
                                 _once(late, fcntl.flock, _taking))):
        with patched:
            ok, message = backend._acquire_lock(str(results))
        assert ok, message
        backend._release_lock(ended)        # and once the lock is taken
        _assert_only(backend, results, manager)
        ended = backend._lock_generation
        backend._release_lock()
        assert other._acquire_lock(str(results))[0]


def test_two_starts_over_the_record_of_a_dead_application(results, manager):
    """Both read the stale record; the slower one removed the file the faster
    one had just locked, and then locked a new one."""
    first, second = manager("a"), manager("b")
    path = results / ".nanometa.lock"
    path.write_text(json.dumps({"pid": DEAD_PID}))
    got = []
    exists = _once(lambda: got.append(second._acquire_lock(str(results))[0]),
                   BackendManager._process_exists)
    with patch.object(BackendManager, "_process_exists", staticmethod(exists)):
        got.append(first._acquire_lock(str(results))[0])
    if len(got) == 1:                       # the record was never asked about
        got.append(second._acquire_lock(str(results))[0])
    assert sorted(got) == [False, True]


def test_a_descriptor_left_by_a_dead_application_does_not_hold_the_folder(
        results, manager):
    """A worker forked by an application that died shares its open file."""
    path = results / ".nanometa.lock"
    with open(path, "a+") as left:
        fcntl.flock(left.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        left.write(json.dumps({"pid": DEAD_PID}))
        left.flush()
        backend = manager("a")
        ok, message = backend._acquire_lock(str(results))
        assert ok, message
        _assert_only(backend, results, manager)


def test_a_probe_follows_the_file_that_is_there_now(results, manager):
    """The probe opened the file of a run that ended, and another run has
    begun by the time it asks for the flock."""
    first, second = manager("a"), manager("b")
    assert first._acquire_lock(str(results))[0]

    def hand_over():
        first._release_lock()
        assert second._acquire_lock(str(results))[0]

    flock = _once(hand_over, fcntl.flock,
                  lambda _fd, operation: operation & fcntl.LOCK_SH)
    with patch.object(run_lock.fcntl, "flock", flock):
        assert run_lock.analysis_lock_held(str(results)) is True
    assert flock.ran


# -- a lock file another user left ---------------------------------------------

def _left_by_another_user(results, **record):
    """A lock file this user can read, not write, in a shared folder."""
    path = results / ".nanometa.lock"
    path.write_text(json.dumps(record))
    path.chmod(0o444)
    return path


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write any file")
def test_an_unwritable_lock_of_a_dead_application_does_not_hold_the_folder(
        results, manager):
    _left_by_another_user(results, pid=DEAD_PID)
    backend = manager("a")
    ok, message = backend._acquire_lock(str(results))
    assert ok, message
    _assert_only(backend, results, manager)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write any file")
def test_an_unwritable_lock_in_use_or_unread_stays(results, manager):
    path = _left_by_another_user(results, pid=os.getppid())     # it lives
    assert manager("a")._acquire_lock(str(results))[0] is False
    path.chmod(0o644)
    _left_by_another_user(results, pid=DEAD_PID)
    with open(path) as held:                # the flock outlives its record
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        ok, message = manager("a")._acquire_lock(str(results))
        assert not ok and "already running" in message
    path.chmod(0)
    ok, message = manager("a")._acquire_lock(str(results))
    assert not ok and message.startswith("Error acquiring lock")
    assert path.exists()


# -- whose pipeline the record names -------------------------------------------

def test_another_program_with_the_pipelines_number_is_no_orphan(
        results, manager):
    """After a power loss the number in the lock can be any program's."""
    path = results / ".nanometa.lock"
    other = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(60)"])
    try:
        created = creation_time(other.pid)
        for recorded, orphan in ((created, True), (created - 60, True),
                                 (created + 86_400, True), (None, True),
                                 (created - 86_400, False)):
            path.write_text(json.dumps({
                "pid": DEAD_PID, "nextflow_pid": other.pid,
                "nextflow_created": recorded}))
            found = run_lock.read_orphan_run(str(results))
            assert (found is not None) is orphan, recorded
        assert manager("a")._acquire_lock(str(results))[0]
    finally:
        other.kill()
        other.wait()


def test_the_lock_records_when_its_pipeline_was_created(results, manager):
    backend = manager("a")
    assert backend._acquire_lock(str(results))[0]
    backend._record_nextflow_pid(os.getppid())
    record = json.loads((results / ".nanometa.lock").read_text())
    assert record["nextflow_created"] == creation_time(os.getppid())
    backend._release_lock()
