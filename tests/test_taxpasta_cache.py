"""The taxpasta table is computed once per change.

The Reports page pivots every ``taxpasta/*.tsv`` into its top taxa x
samples table on each request, and the React page asks on every run.status.
Caching the raw rows (0d074a9) left the pivot on every request (65 ms at 96
profiles of 3,100 taxa, review of 2026-11-29) and held about 100 MB of rows
for a 25-row table. ``load_taxpasta_table`` now keeps the computed table per
(folder, top_n) on the tuple of its profiles' keys; no raw row is kept.
"""

import os
import time

import pandas as pd
import pytest

from nanometa_live.core.utils import racy_stamps
from nanometa_live.core.utils import taxpasta_loader as tl
from nanometa_live.viewmodels import reports as rv

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh():
    tl.clear_taxpasta_cache()
    yield
    tl.clear_taxpasta_cache()


@pytest.fixture
def reads(monkeypatch):
    """The names of the files ``pandas.read_csv`` was asked to read, in order."""
    seen = []
    real = pd.read_csv

    def counting(path, *args, **kwargs):
        seen.append(os.path.basename(str(path)))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(tl.pd, "read_csv", counting)
    return seen


def _profiles(root, n=3, taxa=2):
    tp = root / "taxpasta"
    tp.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        lines = "".join(f"{1000 + t}\t{(t + 1) * 10 + i}\n" for t in range(taxa))
        (tp / f"barcode{i:02d}.tsv").write_text("taxonomy_id\tcount\n" + lines)
    return tp


def _settle():
    """Let the files age past the racy window, as a poll's files have: a
    table read within it is read again (``core/utils/racy_stamps``)."""
    time.sleep(racy_stamps.RACY_WINDOW_NS / 1e9 + 0.02)


def _bump(path, text):
    """Rewrite ``path`` and move its mtime forward, whatever the clock's grain."""
    st = path.stat()
    path.write_text(text)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


def _counts(table, taxid):
    return next(t for t in table.taxa if t.taxid == taxid).counts


def test_two_loads_with_nothing_changed_read_each_profile_once(tmp_path, reads):
    _profiles(tmp_path, n=3, taxa=40)
    _settle()
    first = tl.load_taxpasta_table(str(tmp_path), 25)
    second = tl.load_taxpasta_table(str(tmp_path), 25)
    assert sorted(reads) == ["barcode00.tsv", "barcode01.tsv", "barcode02.tsv"]
    assert second is first                      # the computed table itself, shared
    assert len(first.taxa) == 25 and first.samples == ("barcode00", "barcode01", "barcode02")


def test_the_table_is_the_pivot_of_the_rows(tmp_path):
    """One pivot: the memoised table and the rows' view are the same."""
    _profiles(tmp_path, n=4, taxa=30)
    names = {1003: "Francisella tularensis"}
    rows = tl._read_rows([f for f, _key in tl._profiles(tmp_path / "taxpasta")])
    from_rows = rv.taxpasta_view(rows, names)
    from_table = rv.taxpasta_view_of(tl.load_taxpasta_table(str(tmp_path), rv.TAXPASTA_TOP_N), names)
    assert from_table == from_rows
    assert from_table.taxa[0].total >= from_table.taxa[-1].total


def test_a_rewritten_profile_is_read_again(tmp_path, reads):
    tp = _profiles(tmp_path)
    tl.load_taxpasta_table(str(tmp_path), 25)
    reads.clear()
    # Same size, newer mtime.
    _bump(tp / "barcode01.tsv", "taxonomy_id\tcount\n1000\t99\n1001\t21\n")
    table = tl.load_taxpasta_table(str(tmp_path), 25)
    assert "barcode01.tsv" in reads
    assert _counts(table, 1000) == (10, 99, 12)
    reads.clear()
    # A different size with the mtime put back: the key still differs.
    path = tp / "barcode02.tsv"
    st = path.stat()
    path.write_text("taxonomy_id\tcount\n1000\t12345\n")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    table = tl.load_taxpasta_table(str(tmp_path), 25)
    assert "barcode02.tsv" in reads
    assert _counts(table, 1000) == (10, 99, 12345)


def test_a_new_or_deleted_profile_changes_the_answer(tmp_path):
    tp = _profiles(tmp_path)
    tl.load_taxpasta_table(str(tmp_path), 25)
    (tp / "barcode09.tsv").write_text("taxonomy_id\tcount\n1000\t7\n")
    assert "barcode09" in tl.load_taxpasta_table(str(tmp_path), 25).samples
    (tp / "barcode00.tsv").unlink()
    assert "barcode00" not in tl.load_taxpasta_table(str(tmp_path), 25).samples
    for p in tp.iterdir():
        p.unlink()
    assert tl.load_taxpasta_table(str(tmp_path), 25) is None


def test_a_folder_replaced_by_another_of_the_same_names_sizes_and_times(tmp_path):
    """A renamed folder: the profiles' inodes tell the new files from the old."""
    tp = _profiles(tmp_path, n=1)
    old = tl.load_taxpasta_table(str(tmp_path), 25)
    st = (tp / "barcode00.tsv").stat()
    tp.rename(tmp_path / "taxpasta.old")
    new = _profiles(tmp_path, n=1)
    path = new / "barcode00.tsv"
    path.write_text("taxonomy_id\tcount\n1000\t99\n1001\t20\n")    # same size as before
    assert path.stat().st_size == st.st_size
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    table = tl.load_taxpasta_table(str(tmp_path), 25)
    assert _counts(table, 1000) == (99,) and _counts(old, 1000) == (10,)
    # And the moved folder, read under its new name, is its own answer.
    os.rename(tmp_path / "taxpasta.old", tmp_path / "other")
    (tmp_path / "moved").mkdir()
    os.rename(tmp_path / "other", tmp_path / "moved" / "taxpasta")
    assert _counts(tl.load_taxpasta_table(str(tmp_path / "moved"), 25), 1000) == (10,)


def test_top_n_is_part_of_the_key(tmp_path):
    _profiles(tmp_path, n=2, taxa=30)
    assert len(tl.load_taxpasta_table(str(tmp_path), 25).taxa) == 25
    assert len(tl.load_taxpasta_table(str(tmp_path), 5).taxa) == 5


def test_two_folders_are_answered_apart(tmp_path):
    _profiles(tmp_path / "a", n=1)
    tp_b = _profiles(tmp_path / "b", n=1)
    (tp_b / "barcode00.tsv").write_text("taxonomy_id\tcount\n562\t5\n")
    assert {t.taxid for t in tl.load_taxpasta_table(str(tmp_path / "a"), 25).taxa} == {1000, 1001}
    assert {t.taxid for t in tl.load_taxpasta_table(str(tmp_path / "b"), 25).taxa} == {562}


def test_the_table_is_read_only(tmp_path):
    _profiles(tmp_path)
    table = tl.load_taxpasta_table(str(tmp_path), 25)
    with pytest.raises(AttributeError):
        table.taxa[0].total = 0
    assert isinstance(table.taxa, tuple) and isinstance(table.taxa[0].counts, tuple)


def test_an_unreadable_profile_is_read_again_when_it_changes(tmp_path,
                                                             monkeypatch):
    """A build with a profile that could not be read is kept under its
    key, which holds each profile's ctime: a change of permissions makes
    the profile readable and moves its ctime, so it is read again."""
    tp = _profiles(tmp_path, n=1)
    real = tl.pd.read_csv
    monkeypatch.setattr(tl.pd, "read_csv", lambda *a, **k: (_ for _ in ()).throw(PermissionError("denied")))
    assert tl.load_taxpasta_table(str(tmp_path), 25) is None
    monkeypatch.setattr(tl.pd, "read_csv", real)
    os.chmod(tp / "barcode00.tsv", 0o644)
    assert tl.load_taxpasta_table(str(tmp_path), 25) is not None


def test_a_never_readable_profile_is_read_once_per_change(tmp_path,
                                                          monkeypatch, reads):
    """A profile that stays unreadable cost a full build on every call
    (about 0.85 s at 96 profiles of 3,100 taxa): the failed build is kept
    under the profiles' keys until one of them changes."""
    tp = _profiles(tmp_path, n=2)
    _settle()
    counting = tl.pd.read_csv

    def denied(path, *args, **kwargs):
        if os.path.basename(str(path)) == "barcode01.tsv":
            reads.append("barcode01.tsv")
            raise PermissionError("denied")
        return counting(path, *args, **kwargs)

    monkeypatch.setattr(tl.pd, "read_csv", denied)
    first = tl.load_taxpasta_table(str(tmp_path), 25)
    assert first.samples == ("barcode00",)
    assert reads == ["barcode00.tsv", "barcode01.tsv"]
    reads.clear()
    assert tl.load_taxpasta_table(str(tmp_path), 25) is first
    assert reads == []
    monkeypatch.setattr(tl.pd, "read_csv", counting)
    os.chmod(tp / "barcode01.tsv", 0o644)          # its ctime moves
    again = tl.load_taxpasta_table(str(tmp_path), 25)
    assert again.samples == ("barcode00", "barcode01")
    assert sorted(reads) == ["barcode00.tsv", "barcode01.tsv"]


def test_the_memo_holds_tables_not_rows_and_is_bounded(tmp_path, reads):
    """A folder of many rows answers from its table, whatever its size; the
    memo keeps at most _MEMO_MAX tables of at most top_n taxa."""
    _profiles(tmp_path / "big", n=20, taxa=500)          # 10,000 rows
    _settle()
    tl.load_taxpasta_table(str(tmp_path / "big"), 25)
    reads.clear()
    tl.load_taxpasta_table(str(tmp_path / "big"), 25)
    assert reads == []
    for i in range(tl._MEMO_MAX + 3):
        _profiles(tmp_path / f"f{i}", n=1)
        tl.load_taxpasta_table(str(tmp_path / f"f{i}"), 25)
    assert len(tl._table_memo) == tl._MEMO_MAX
    for _keys, table, _started in tl._table_memo.values():
        assert isinstance(table, tl.TaxpastaTable) and len(table.taxa) <= 25


def test_the_reset_paths_empty_it(tmp_path):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf.instrument import reset_caches

    _profiles(tmp_path)
    for reset in (clear_all_loader_caches, reset_caches):
        tl.load_taxpasta_table(str(tmp_path), 25)
        assert tl._table_memo
        reset()
        assert not tl._table_memo, reset.__name__


def test_a_permission_change_in_the_same_clock_tick_is_seen(tmp_path,
                                                           monkeypatch):
    """On Linux the kernel stamps from a clock that advances once per tick,
    so a change of permissions made in the same tick as the build moves no
    ctime. A table built within the racy window of its profiles' stamps is
    read again (``racy_stamps``); the tick is reproduced here by freezing
    the stamps the memo sees."""
    tp = _profiles(tmp_path, n=1)
    frozen = tl._profiles(tp)
    real = tl.pd.read_csv
    monkeypatch.setattr(tl, "_profiles", lambda base: frozen)
    monkeypatch.setattr(tl.pd, "read_csv", lambda *a, **k: (_ for _ in ()).throw(PermissionError("denied")))
    assert tl.load_taxpasta_table(str(tmp_path), 25) is None
    monkeypatch.setattr(tl.pd, "read_csv", real)        # made readable
    assert tl.load_taxpasta_table(str(tmp_path), 25) is not None
