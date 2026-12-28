"""A background job that Dash ends gives its pipes back.

Soak of 2026-11-27 (two hours, real time, two barcodes): the app's open pipe
ends rose from 43 to 463 at a steady rate while threads and memory stayed
flat. Dash's ``DiskcacheManager.terminate_job`` ends a job through psutil and
waits for it there. That wait collects the child's exit status, so
``multiprocess`` never sees the process finish and keeps its Process object,
and the two pipe ends the object holds, for the life of the app.
"""

import os
import subprocess
import sys
import time

import diskcache
import multiprocess
import psutil
import pytest
from dash import DiskcacheManager

import background_jobs_helper as jobs
from nanometa_live.app.utils.background_manager import ReapingDiskcacheManager

pytestmark = pytest.mark.skipif(
    os.name != "posix", reason="process handles and pipes as on POSIX")


def _held_by_multiprocess(pid: int) -> bool:
    return any(p.pid == pid for p in multiprocess.active_children())


def _running(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _wait_until(condition, seconds: float = 20.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return bool(condition())


def _start_job(manager, target=jobs.sleep_job, argument=120) -> int:
    pid = manager.call_job_fn("job-key", target, argument, {})
    assert _wait_until(lambda: psutil.pid_exists(pid))
    return pid


@pytest.fixture
def manager(tmp_path):
    cache = diskcache.Cache(str(tmp_path / "cache"))
    yield ReapingDiskcacheManager(cache)
    cache.close()


class TestDashKeepsTheHandle:
    """Why the subclass exists. If this fails, Dash has changed and
    ``ReapingDiskcacheManager.terminate_job`` may no longer be needed."""

    def test_a_job_ended_by_dash_stays_held(self, tmp_path):
        cache = diskcache.Cache(str(tmp_path / "cache"))
        stock = DiskcacheManager(cache)
        pid = _start_job(stock)
        try:
            stock.terminate_job(pid)
            assert not _running(pid)
            assert _held_by_multiprocess(pid)
        finally:
            for process in multiprocess.active_children():
                if process.pid == pid:           # let this test's handle go
                    process._popen.returncode = -9
            multiprocess.active_children()
            cache.close()


class TestATerminatedJobIsReleased:
    def test_the_job_is_stopped_and_no_longer_held(self, manager):
        pid = _start_job(manager)
        manager.terminate_job(str(pid))          # Dash passes the id as text
        assert not _running(pid)
        assert not _held_by_multiprocess(pid)

    def test_the_pipe_to_the_job_is_closed(self, manager):
        pid = _start_job(manager)
        handle = next(p for p in multiprocess.active_children() if p.pid == pid)
        sentinel = handle.sentinel
        os.fstat(sentinel)                       # open while the job runs
        del handle
        manager.terminate_job(pid)
        with pytest.raises(OSError):
            os.fstat(sentinel)

    def test_processes_the_job_started_are_stopped_too(self, manager, tmp_path):
        pid_file = tmp_path / "grandchild.pid"
        pid = _start_job(manager, jobs.job_with_a_subprocess, str(pid_file))
        assert _wait_until(lambda: pid_file.exists() and pid_file.read_text())
        grandchild = int(pid_file.read_text())
        assert _running(grandchild)
        manager.terminate_job(pid)
        assert _wait_until(lambda: not _running(grandchild), 5.0)
        assert not _running(pid)


class TestWhatIsNotARunningJob:
    def test_a_job_that_already_ended_is_ignored(self, manager):
        pid = _start_job(manager, argument=0)
        assert _wait_until(lambda: not _running(pid))
        manager.terminate_job(pid)
        assert not _held_by_multiprocess(pid)

    def test_no_job_id_is_ignored(self, manager):
        manager.terminate_job(None)

    def test_a_process_the_manager_did_not_start_is_left_alone(self, manager):
        """The job id arrives in the request's query string."""
        other = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)"])
        try:
            manager.terminate_job(other.pid)
            time.sleep(0.3)
            assert other.poll() is None
        finally:
            other.kill()
            other.wait()


class TestTheAppUsesIt:
    def test_the_app_builds_the_reaping_manager(self, tmp_path, monkeypatch):
        from nanometa_live.app import app as app_module

        for name in ("background_callback_manager", "_cache",
                     "_cache_dir_for_atexit"):
            monkeypatch.setattr(app_module, name, None)
        built = app_module._ensure_background_callback_manager(str(tmp_path))
        assert isinstance(built, ReapingDiskcacheManager)
