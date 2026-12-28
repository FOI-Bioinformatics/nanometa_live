"""The real-time batch snapshots are parsed once per file version.

``viewmodels/qc_inputs._processed_files`` counts the files the
``realtime_batch_stats/batch_*_snapshot.json`` records name. A real-time run
writes one snapshot per batch, so a long run holds thousands, and the
per-sample QC view (no memo of its own) read every one on every request:
42.5 ms at 1,920 snapshots against a 5 ms budget (Task 6 report). Each
snapshot's count is now kept on (realpath, st_mtime_ns, st_size, st_ino):
an unchanged snapshot is not parsed again, a rewritten one is, a removed
one is forgotten, and both reset paths empty the memo.
"""

import json
import os
import time
from unittest.mock import patch

import pytest

from tests import qc_trees

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


def _results(tmp_path, batches=3, files=2):
    root = tmp_path / "results"
    for b in range(1, batches + 1):
        qc_trees.write_batch_stats(root, b, files=files, estimated_reads=100)
    qc_trees.backdate(root)
    return str(root)


def _counted(main_dir):
    """(processed files, snapshots parsed by this call)."""
    from nanometa_live.viewmodels import qc_inputs
    with patch.object(qc_inputs.json, "load", wraps=json.load) as load:
        total = qc_inputs._processed_files(main_dir)
    return total, load.call_count


def _rewrite(main_dir, batch, files, *, later=5):
    path = os.path.join(main_dir, "realtime_batch_stats",
                        f"batch_{batch}_snapshot.json")
    qc_trees.write_batch_stats(main_dir, batch, files=files,
                               estimated_reads=100)
    at = time.time() - 30 + later
    os.utime(path, (at, at))
    return path


def test_a_second_request_parses_no_unchanged_snapshot(tmp_path):
    main_dir = _results(tmp_path)
    assert _counted(main_dir) == (6, 3)
    assert _counted(main_dir) == (6, 0)


def test_a_rewritten_snapshot_is_parsed_again(tmp_path):
    main_dir = _results(tmp_path)
    assert _counted(main_dir) == (6, 3)
    _rewrite(main_dir, 2, files=7)
    assert _counted(main_dir) == (11, 1)
    assert _counted(main_dir) == (11, 0)


def test_a_snapshot_replaced_in_the_same_second_is_parsed_again(tmp_path):
    """Same mtime and size, another file (a new inode): read again."""
    main_dir = _results(tmp_path)
    assert _counted(main_dir) == (6, 3)
    path = os.path.join(main_dir, "realtime_batch_stats",
                        "batch_3_snapshot.json")
    stat = os.stat(path)
    os.remove(path)
    keep = os.path.join(main_dir, "keep_inode_busy.json")
    with open(keep, "w") as fh:  # the freed inode is not reused at once
        fh.write("{}")
    qc_trees.write_batch_stats(main_dir, 3, files=5, estimated_reads=100)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert os.stat(path).st_size == stat.st_size
    assert _counted(main_dir) == (9, 1)


def test_a_removed_snapshot_is_forgotten(tmp_path):
    from nanometa_live.viewmodels import qc_inputs
    main_dir = _results(tmp_path)
    assert _counted(main_dir) == (6, 3)
    os.remove(os.path.join(main_dir, "realtime_batch_stats",
                           "batch_1_snapshot.json"))
    assert _counted(main_dir) == (4, 0)
    held = qc_inputs._snapshot_counts[os.path.realpath(
        os.path.join(main_dir, "realtime_batch_stats"))]
    assert sorted(held) == ["batch_2_snapshot.json", "batch_3_snapshot.json"]


def test_an_unreadable_snapshot_is_read_again(tmp_path):
    main_dir = _results(tmp_path, batches=2)
    path = os.path.join(main_dir, "realtime_batch_stats",
                        "batch_9_snapshot.json")
    with open(path, "w") as fh:
        fh.write('{"batch_info": ')  # cut off mid-write
    assert _counted(main_dir) == (4, 3)
    assert _counted(main_dir) == (4, 1)


def test_the_memo_holds_a_few_folders(tmp_path):
    from nanometa_live.viewmodels import qc_inputs
    for i in range(qc_inputs._SNAPSHOT_FOLDERS_MAX + 2):
        _counted(_results(tmp_path / f"r{i}", batches=1))
    assert len(qc_inputs._snapshot_counts) == qc_inputs._SNAPSHOT_FOLDERS_MAX


def test_both_reset_paths_empty_the_memo(tmp_path):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.viewmodels import qc_inputs
    from scripts.perf.instrument import reset_caches
    main_dir = _results(tmp_path)
    for reset in (clear_all_loader_caches, reset_caches):
        _counted(main_dir)
        assert qc_inputs._snapshot_counts
        reset()
        assert not qc_inputs._snapshot_counts, reset.__name__
        assert _counted(main_dir) == (6, 3)
