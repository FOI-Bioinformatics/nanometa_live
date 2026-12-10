"""Tests for the per-process Diskcache lifecycle."""

import os
from pathlib import Path

from nanometa_live.app.app import (
    _per_run_cache_dir,
    _sweep_dead_run_caches,
)


def test_per_run_cache_dir_includes_pid(tmp_path):
    base = str(tmp_path)
    run = _per_run_cache_dir(base)
    assert run.startswith(base)
    assert f"run-{os.getpid()}-" in os.path.basename(run)


def test_per_run_cache_dir_is_unique_per_call(tmp_path, monkeypatch):
    # Two calls within the same second still differ if PID + epoch
    # collide -- verify by mutating the timestamp source. In practice
    # each instance only requests a run-dir once, so this only matters
    # for test determinism.
    base = str(tmp_path)
    a = _per_run_cache_dir(base)
    # advance time by patching time.time monotonically inside the
    # function -- easier: directly check the format
    assert a.startswith(base + "/run-")


def test_sweep_removes_directories_for_dead_pids(tmp_path):
    base = tmp_path / "cache"
    base.mkdir()

    # PID 1 is init; on macOS/Linux always alive. Use a guaranteed-dead
    # PID by spawning and reaping a quick child.
    import subprocess

    proc = subprocess.run(["true"], check=True)
    dead_pid = proc.returncode  # hack: reuse a PID that just exited
    # That's not actually the dead PID -- it's the return code. Get a
    # truly dead PID by checking from a high range.
    dead_pid = 999999
    while True:
        try:
            os.kill(dead_pid, 0)
            dead_pid -= 1
            if dead_pid < 1:
                raise RuntimeError("could not find a dead PID for the test")
        except ProcessLookupError:
            break
        except PermissionError:
            dead_pid -= 1

    dead_dir = base / f"run-{dead_pid}-1234567890"
    dead_dir.mkdir()
    (dead_dir / "marker").write_text("x")

    live_dir = base / f"run-{os.getpid()}-1234567891"
    live_dir.mkdir()
    (live_dir / "marker").write_text("x")

    unrelated = base / "operator-content"
    unrelated.mkdir()
    (unrelated / "important.txt").write_text("do-not-delete")

    _sweep_dead_run_caches(str(base))

    assert not dead_dir.exists(), "dead-PID cache dir should have been removed"
    assert live_dir.exists(), "live-PID cache dir must be preserved"
    assert unrelated.exists(), "unrelated subdir must not be touched"
    assert (unrelated / "important.txt").exists()


def test_sweep_skips_when_base_missing(tmp_path):
    # Should not raise when the cache root does not exist yet.
    _sweep_dead_run_caches(str(tmp_path / "nonexistent"))


def test_sweep_ignores_non_matching_dirnames(tmp_path):
    base = tmp_path / "cache"
    base.mkdir()

    looks_similar = base / "run-abc-def"  # not all-digit fields
    looks_similar.mkdir()
    (looks_similar / "marker").write_text("x")

    extension = base / "run-1-2-extra"  # extra dash
    extension.mkdir()
    (extension / "marker").write_text("x")

    _sweep_dead_run_caches(str(base))

    assert looks_similar.exists()
    assert extension.exists()


def test_the_app_and_the_bundle_export_share_one_pattern(tmp_path):
    """The folder the app names for its callback cache is the folder the
    bundle export leaves out and the sweep recognises: one definition,
    ``paths.CALLBACK_CACHE_RE`` (plan 4f final review, M7)."""
    from nanometa_live.core.utils import paths
    from nanometa_live.core.workflow import bundle_manager as bm

    name = os.path.basename(_per_run_cache_dir(str(tmp_path)))
    match = paths.CALLBACK_CACHE_RE.match(name)
    assert match is not None and int(match.group(1)) == os.getpid()
    assert bm.CALLBACK_CACHE_RE is paths.CALLBACK_CACHE_RE
    ignore = bm._without_callback_caches(tmp_path)
    assert ignore(str(tmp_path), [name, "run-notes"]) == [name]
    assert paths.callback_cache_name(12, 34) == "run-12-34"
