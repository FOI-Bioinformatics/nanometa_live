"""Each export of the report writes a new subfolder (plan 4c, decision 1).

Dash wrote the report straight into the folder the operator typed, so a
second export into the same folder replaced the first without a word. The
subfolder is claimed with an atomic ``mkdir`` so two exports started in the
same second (two tabs, or Dash and ``/v2``) cannot share it.
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

import pytest

from nanometa_live.core.export.report_folder import new_report_folder

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 3, 14, 5, 9)
STAMP = "nanometa_report_2026-12-03_14-05-09"


def test_the_folder_is_named_by_the_time(tmp_path):
    folder = new_report_folder(tmp_path, NOW)
    assert folder == tmp_path / STAMP
    assert folder.is_dir()


def test_a_taken_name_gets_the_first_free_suffix(tmp_path):
    first = new_report_folder(tmp_path, NOW)
    (first / "report.html").write_text("first")
    second = new_report_folder(tmp_path, NOW)
    third = new_report_folder(tmp_path, NOW)
    assert second == tmp_path / f"{STAMP}_2"
    assert third == tmp_path / f"{STAMP}_3"
    assert (first / "report.html").read_text() == "first"
    assert list(second.iterdir()) == []


def test_a_missing_base_is_created(tmp_path):
    base = tmp_path / "a" / "b"
    folder = new_report_folder(base, NOW)
    assert folder.parent == base and folder.is_dir()


def test_a_base_that_is_a_file_is_refused(tmp_path):
    base = tmp_path / "file"
    base.write_text("x")
    with pytest.raises(OSError):
        new_report_folder(base, NOW)


def test_concurrent_callers_get_distinct_folders(tmp_path):
    results: list[Path] = []
    lock = threading.Lock()
    barrier = threading.Barrier(8)

    def claim():
        barrier.wait()
        folder = new_report_folder(tmp_path, NOW)
        with lock:
            results.append(folder)

    threads = [threading.Thread(target=claim) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(results)) == 8
