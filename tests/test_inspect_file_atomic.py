"""inspect.txt is complete or absent (final review of plan 4e, I3).

Every later index build trusts an existing ``inspect.txt``. A kraken2-inspect
that fails or times out after writing part of its output must therefore leave
no file behind, and a successful one must replace the file in one step.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from nanometa_live.core.utils import kraken_utils


def _fake_db(tmp_path: Path) -> Path:
    db = tmp_path / "db"
    db.mkdir()
    for name in kraken_utils.KRAKEN_REQUIRED_FILES:
        (db / name).write_bytes(b"x")
    return db


def _fake_inspect(bin_dir: Path, body: str) -> None:
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "kraken2-inspect"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def fake_path(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return bin_dir


def test_a_failed_inspect_leaves_no_inspect_file(tmp_path, fake_path):
    db = _fake_db(tmp_path)
    _fake_inspect(fake_path, 'echo "  50.00\t5\t5\tS\t1\tpartial"\nexit 1\n')
    ok, _ = kraken_utils.inspect_kraken_db(str(db), str(db / "inspect.txt"))
    assert ok is False
    assert not (db / "inspect.txt").exists()
    assert [p.name for p in db.iterdir() if "inspect" in p.name] == []


def test_a_timed_out_inspect_leaves_no_inspect_file(tmp_path, fake_path, monkeypatch):
    db = _fake_db(tmp_path)
    _fake_inspect(fake_path, 'echo "  50.00\t5\t5\tS\t1\tpartial"\nexit 0\n')
    real_run = subprocess.run

    def run_then_time_out(cmd, *args, **kwargs):
        real_run(cmd, *args, **kwargs)
        raise subprocess.TimeoutExpired(cmd, 300)

    monkeypatch.setattr(kraken_utils.subprocess, "run", run_then_time_out)
    ok, _ = kraken_utils.inspect_kraken_db(str(db), str(db / "inspect.txt"))
    assert ok is False
    assert [p.name for p in db.iterdir() if "inspect" in p.name] == []


def test_a_successful_inspect_writes_the_whole_file(tmp_path, fake_path):
    db = _fake_db(tmp_path)
    _fake_inspect(fake_path, 'echo "100.00\t9\t0\tR\t1\troot"\nexit 0\n')
    ok, _ = kraken_utils.inspect_kraken_db(str(db), str(db / "inspect.txt"))
    assert ok is True
    assert (db / "inspect.txt").read_text() == "100.00\t9\t0\tR\t1\troot\n"
    assert [p.name for p in db.iterdir() if "inspect" in p.name] == ["inspect.txt"]


def test_the_indexer_writes_inspect_through_a_temporary_name(tmp_path, monkeypatch):
    """database_indexer's own write of inspect.txt is atomic too."""
    from nanometa_live.core.taxonomy import database_indexer

    db = _fake_db(tmp_path)
    text = "100.00\t9\t0\tR\t1\troot\n"
    monkeypatch.setattr(
        database_indexer.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, text, ""),
    )
    written = []
    monkeypatch.setattr(
        database_indexer, "atomic_write_text",
        lambda path, body: written.append((Path(path).name, body)),
    )
    builder = database_indexer.DatabaseIndexBuilder()
    monkeypatch.setattr(builder, "build_from_inspect", lambda *a, **k: "built")
    assert builder.build_from_kraken2_inspect(str(db)) == "built"
    assert written == [("inspect.txt", text)]
