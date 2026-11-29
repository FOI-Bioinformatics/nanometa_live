"""The taxpasta profiles are read once per change.

``load_taxpasta_long`` re-read every ``taxpasta/*.tsv`` on each call; the
Reports page calls it on every request, and the React page asks on every
run.status (131 ms per request at 96 samples, 2026-11-29). The loader now
keeps each profile's rows on ``(realpath, st_mtime_ns, st_size)`` and the
folder's answer on the set of those keys.
"""

import os

import pandas as pd
import pytest

from nanometa_live.core.utils import taxpasta_loader as tl

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh():
    tl.clear_taxpasta_cache()
    yield
    tl.clear_taxpasta_cache()


@pytest.fixture
def reads(monkeypatch):
    """The paths ``pandas.read_csv`` was asked to read, in order."""
    seen = []
    real = pd.read_csv

    def counting(path, *args, **kwargs):
        seen.append(os.path.basename(str(path)))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(tl.pd, "read_csv", counting)
    return seen


def _profiles(root, n=3):
    tp = root / "taxpasta"
    tp.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (tp / f"barcode{i:02d}.tsv").write_text(f"taxonomy_id\tcount\n263\t{100 + i}\n1392\t{i}\n")
    return tp


def _bump(path, text):
    """Rewrite ``path`` and move its mtime forward, whatever the clock's grain."""
    st = path.stat()
    path.write_text(text)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


def test_two_loads_with_nothing_changed_parse_each_profile_once(tmp_path, reads):
    _profiles(tmp_path)
    first = tl.load_taxpasta_long(str(tmp_path))
    second = tl.load_taxpasta_long(str(tmp_path))
    assert sorted(reads) == ["barcode00.tsv", "barcode01.tsv", "barcode02.tsv"]
    assert second == first
    assert {"sample": "barcode01", "taxid": 263, "count": 101} in second


def test_a_rewritten_profile_is_parsed_again(tmp_path, reads):
    tp = _profiles(tmp_path)
    tl.load_taxpasta_long(str(tmp_path))
    reads.clear()
    # Same size, newer mtime.
    _bump(tp / "barcode01.tsv", "taxonomy_id\tcount\n263\t999\n1392\t1\n")
    rows = tl.load_taxpasta_long(str(tmp_path))
    assert reads == ["barcode01.tsv"]
    assert {"sample": "barcode01", "taxid": 263, "count": 999} in rows
    assert {"sample": "barcode01", "taxid": 263, "count": 101} not in rows
    reads.clear()
    # A different size with the mtime put back: the key still differs.
    path = tp / "barcode02.tsv"
    st = path.stat()
    path.write_text("taxonomy_id\tcount\n263\t12345\n")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    rows = tl.load_taxpasta_long(str(tmp_path))
    assert reads == ["barcode02.tsv"]
    assert {"sample": "barcode02", "taxid": 263, "count": 12345} in rows


def test_a_new_or_deleted_profile_changes_the_answer(tmp_path, reads):
    tp = _profiles(tmp_path)
    tl.load_taxpasta_long(str(tmp_path))
    reads.clear()
    (tp / "barcode09.tsv").write_text("taxonomy_id\tcount\n263\t7\n")
    rows = tl.load_taxpasta_long(str(tmp_path))
    assert reads == ["barcode09.tsv"]
    assert {"sample": "barcode09", "taxid": 263, "count": 7} in rows
    (tp / "barcode00.tsv").unlink()
    rows = tl.load_taxpasta_long(str(tmp_path))
    assert not any(r["sample"] == "barcode00" for r in rows)
    assert reads == ["barcode09.tsv"]
    for p in tp.iterdir():
        p.unlink()
    assert tl.load_taxpasta_long(str(tmp_path)) == []


def test_two_folders_are_answered_apart(tmp_path, reads):
    _profiles(tmp_path / "a", n=1)
    tp_b = _profiles(tmp_path / "b", n=1)
    (tp_b / "barcode00.tsv").write_text("taxonomy_id\tcount\n562\t5\n")
    a = tl.load_taxpasta_long(str(tmp_path / "a"))
    b = tl.load_taxpasta_long(str(tmp_path / "b"))
    assert {r["taxid"] for r in a} == {263, 1392}
    assert {r["taxid"] for r in b} == {562}


def test_the_answer_is_read_only_and_a_callers_list_is_its_own(tmp_path):
    _profiles(tmp_path)
    rows = tl.load_taxpasta_long(str(tmp_path))
    with pytest.raises(TypeError):
        rows[0]["count"] = 0
    rows.clear()
    assert len(tl.load_taxpasta_long(str(tmp_path))) == 6


def test_an_unreadable_profile_is_not_cached(tmp_path, reads, monkeypatch):
    _profiles(tmp_path, n=1)
    real = tl.pd.read_csv
    monkeypatch.setattr(tl.pd, "read_csv", lambda *a, **k: (_ for _ in ()).throw(PermissionError("denied")))
    assert tl.load_taxpasta_long(str(tmp_path)) == []
    monkeypatch.setattr(tl.pd, "read_csv", real)
    assert len(tl.load_taxpasta_long(str(tmp_path))) == 2


def test_the_cache_is_bounded_by_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "_ROWS_MAX", 4)
    _profiles(tmp_path, n=3)                     # 6 rows in all
    rows = tl.load_taxpasta_long(str(tmp_path))
    assert len(rows) == 6                        # the answer is whole
    assert tl.cached_rows() <= 4
    # A folder answer would hold rows the budget dropped: none is kept.
    assert not tl._folder_memo
    assert len(tl.load_taxpasta_long(str(tmp_path))) == 6


def test_the_reset_paths_empty_it(tmp_path):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf.instrument import reset_caches

    for reset in (clear_all_loader_caches, reset_caches):
        _profiles(tmp_path)
        tl.load_taxpasta_long(str(tmp_path))
        assert tl.cached_rows() > 0 and tl._folder_memo
        reset()
        assert tl.cached_rows() == 0, reset.__name__
        assert not tl._profile_cache and not tl._folder_memo, reset.__name__
