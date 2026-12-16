"""The freshness walk's snapshot answers the fingerprints of its epoch.

``check_data_freshness`` stats every file of the watched folders; on a hub
tick after a change, the per-sample mtime-cache entries fingerprinted their
own folders again, about 17,000 more ``stat`` calls at 96 samples of 60
batches for a change in one sample. The walk now keeps per-folder sums and
listings (``walk_snapshot.WalkSnapshot``), and within the same epoch a
fingerprint, a listing (``glob_dir``) and the subfolders of a watched folder
are answered from it. These tests pin that the answers equal the
filesystem's and that a change after the walk is seen by the next walk.
"""

import glob
import os
import time
from pathlib import Path

import pytest

from nanometa_live.core.utils import loader_utils as lu
from nanometa_live.core.utils import walk_snapshot as ws
from nanometa_live.core.utils.classification_loaders import (
    _sample_fingerprint_paths, load_kraken_data,
)

pytestmark = pytest.mark.unit

REPORT = ("  0.00\t0\t0\tU\t0\tunclassified\n"
          "100.00\t100\t0\tR\t1\troot\n"
          "100.00\t100\t100\tS\t562\t    Escherichia coli\n")


@pytest.fixture(autouse=True)
def _clean():
    lu.clear_all_loader_caches()
    saved = lu._freshness_epoch
    yield
    lu.clear_all_loader_caches()
    lu._freshness_epoch = saved


def _settle(root: Path) -> None:
    then = time.time() - 30
    for d, _dirs, files in os.walk(root):
        for f in files:
            os.utime(os.path.join(d, f), (then, then))


def _tree(root: Path, n: int = 3, batches: int = 4) -> Path:
    kr = root / "kraken2"
    for i in range(1, n + 1):
        s = f"barcode{i:02d}"
        br = kr / s / "batch_reports"
        br.mkdir(parents=True)
        for b in range(batches):
            (br / f"batch_{b}.kraken2.report.txt").write_text(REPORT)
        (kr / s / f"{s}.cumulative.kraken2.report.txt").write_text(REPORT * 2)
    (kr / "barcode01.kraken2.report.txt").write_text(REPORT)        # flat file
    (kr / ".hidden.kraken2.report.txt").write_text(REPORT)          # dotfile
    (root / "seqkit").mkdir()
    (root / "seqkit" / "barcode01.tsv").write_text("x\n")
    _settle(root)
    return root


def _stat_fingerprint(paths):
    """The fingerprint as the filesystem gives it, with no snapshot."""
    saved = ws._snapshot
    ws._snapshot = None
    try:
        return lu._get_path_fingerprint(paths)
    finally:
        ws._snapshot = saved


def _cases(root: Path):
    kr = str(root / "kraken2")
    return [
        [kr],                                              # the aggregate
        _sample_fingerprint_paths(kr, "barcode01"),        # dir + flat files
        _sample_fingerprint_paths(kr, "barcode02"),
        _sample_fingerprint_paths(kr, "barcode99"),        # nothing on disk
        [os.path.join(kr, "barcode01", "batch_reports")],
        [str(root / "seqkit")],
        [os.path.join(kr, "barcode01", "batch_reports",
                      "batch_0.kraken2.report.txt")],     # a deep file: stat
    ]


def test_a_snapshot_fingerprint_equals_the_filesystems(tmp_path):
    root = _tree(tmp_path)
    lu.check_data_freshness(str(root))
    assert ws.current() is not None
    for paths in _cases(root):
        assert lu._get_path_fingerprint(paths) == _stat_fingerprint(paths), paths


def test_the_snapshot_serves_without_a_stat(tmp_path, monkeypatch):
    root = _tree(tmp_path)
    lu.check_data_freshness(str(root))
    kr = str(root / "kraken2")
    expected = _stat_fingerprint(_sample_fingerprint_paths(kr, "barcode02"))
    paths = _sample_fingerprint_paths(kr, "barcode02")

    def no_stat(*_a, **_k):
        raise AssertionError("stat called")

    with monkeypatch.context() as m:
        m.setattr(lu.os, "stat", no_stat)
        got = lu._get_path_fingerprint(paths)
    assert got == expected


def test_a_change_after_the_walk_is_seen_by_the_next_walk(tmp_path):
    root = _tree(tmp_path)
    lu.check_data_freshness(str(root))
    kr = str(root / "kraken2")
    paths = _sample_fingerprint_paths(kr, "barcode02")
    before = lu._get_path_fingerprint(paths)
    new = Path(kr, "barcode02", "batch_reports", "batch_9.kraken2.report.txt")
    new.write_text(REPORT)
    # Same epoch: the snapshot answers what the walk saw.
    assert lu._get_path_fingerprint(paths) == before
    lu.check_data_freshness(str(root))
    after = lu._get_path_fingerprint(paths)
    assert after != before
    assert after == _stat_fingerprint(paths)


def test_another_epoch_or_folder_is_not_served_from_the_snapshot(tmp_path):
    root = _tree(tmp_path / "a")
    other = _tree(tmp_path / "b")
    lu.check_data_freshness(str(root))
    lu._freshness_epoch += 1                 # as a later walk elsewhere would
    assert ws.current() is None
    lu._freshness_epoch -= 1
    paths = _sample_fingerprint_paths(str(other / "kraken2"), "barcode01")
    assert ws.fingerprint_from(ws._snapshot, paths, lu._MAX_FINGERPRINT_FILES) is None
    assert lu._get_path_fingerprint(paths) == _stat_fingerprint(paths)


def test_a_saturated_walk_serves_nothing(tmp_path, monkeypatch):
    root = _tree(tmp_path)
    monkeypatch.setattr(lu, "_MAX_FINGERPRINT_FILES", 3)
    lu.check_data_freshness(str(root))
    snap = ws._snapshot
    assert str(root / "kraken2") not in snap.roots
    assert ws.glob_dir(str(root / "kraken2"), "*") == glob.glob(
        os.path.join(str(root / "kraken2"), "*"))


@pytest.mark.parametrize("pattern", [
    "*.kraken2.report.txt", "*.cumulative.kraken2.report.txt",
    "*_batch*.kraken2.report.txt", ".*", "barcode01*",
])
def test_glob_dir_answers_as_glob(tmp_path, pattern):
    root = _tree(tmp_path)
    lu.check_data_freshness(str(root))
    kr = str(root / "kraken2")
    for folder in (kr, os.path.join(kr, "barcode01", "batch_reports")):
        want = sorted(p for p in glob.glob(os.path.join(folder, pattern))
                      if not os.path.isdir(p))
        assert sorted(ws.glob_dir(folder, pattern)) == want


def test_subfolders_include_a_link_to_a_folder(tmp_path):
    root = _tree(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "batch_reports").mkdir(parents=True)
    os.symlink(elsewhere, root / "kraken2" / "barcode77")
    lu.check_data_freshness(str(root))
    kr = str(root / "kraken2")
    names = sorted(os.path.basename(p) for p in ws.subfolders(kr))
    assert names == ["barcode01", "barcode02", "barcode03", "barcode77"]
    # The walk does not enter the link, so its listing is glob's.
    linked = os.path.join(kr, "barcode77")
    assert ws.glob_dir(linked, "*") == glob.glob(os.path.join(linked, "*"))


def test_a_one_sample_change_stats_no_other_sample(tmp_path, monkeypatch):
    """After a change in one sample, the other samples' cache entries are
    revalidated from the snapshot: no ``os.stat`` under their Kraken2
    folders. (The check for a canonical JSON, one ``stat`` per load before
    the cache, is not part of the fingerprint and is left as it is.)"""
    root = _tree(tmp_path, n=4)
    for i in range(1, 5):
        load_kraken_data(str(root), f"barcode{i:02d}")
    lu.check_data_freshness(str(root))
    for i in range(1, 5):
        load_kraken_data(str(root), f"barcode{i:02d}")
    target = root / "kraken2" / "barcode01" / "batch_reports" / "batch_9.kraken2.report.txt"
    target.write_text(REPORT)
    then = time.time() - 30                  # past the stability window
    os.utime(target, (then, then))
    lu.check_data_freshness(str(root))

    seen = []
    real = os.stat

    def counting(path, *a, **k):
        seen.append(str(path))
        return real(path, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(lu.os, "stat", counting)
        for i in range(2, 5):
            assert not load_kraken_data(str(root), f"barcode{i:02d}").empty
    kr = str(root / "kraken2")
    others = [os.path.join(kr, f"barcode{i:02d}") for i in range(2, 5)]
    assert [p for p in seen if any(p.startswith(o) for o in others)] == []


def test_the_walk_says_whether_a_watched_file_is_settling(tmp_path):
    """The hub reads this after its own walk to follow a report inside the
    stability window at the floor (test_state_hub.py,
    TestASettlingReportIsReadAtTheFloor)."""
    main_dir = tmp_path / "res"
    (main_dir / "kraken2").mkdir(parents=True)
    report = main_dir / "kraken2" / "s1.kraken2.report.txt"
    report.write_text("100.00\t5\t5\tU\t0\tunclassified\n")
    lu.check_data_freshness(str(main_dir))
    assert ws.settling(str(main_dir)) is True
    assert ws.settling(str(tmp_path / "other")) is False
    old = time.time() - 30
    os.utime(report, (old, old))
    lu.check_data_freshness(str(main_dir))
    assert ws.settling(str(main_dir)) is False
