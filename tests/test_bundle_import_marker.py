"""An import reports its steps, cancels only before it writes, and an
interrupted one is stated (plan 4f, decisions 4 and 15).

``BundleManager.import_bundle`` writes the marker
``<home>/.bundle-import-in-progress.json`` before its first write into the
installation and removes it once the copy finished and the post-copy
checksum pass found nothing wrong. A marker found while no import holds the
preparation lock means an import stopped partway, and the readiness
checklist says so in a CRITICAL row "Bundle Import".
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow import bundle_manager
from nanometa_live.core.workflow.bundle_children import BundleCancelled
from nanometa_live.core.workflow.bundle_import_marker import (
    MARKER_NAME,
    ImportMarker,
    clear_marker,
    interrupted_import,
    read_marker,
    write_marker,
)
from nanometa_live.core.workflow.bundle_manager import (
    COPY_NOT_CANCELLABLE,
    IMPORT_CHECKING,
    IMPORT_EXTRACTING,
    IMPORT_REVERIFYING,
    BundleManager,
)
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.readiness_checker import (
    ReadinessChecker,
    Severity,
)


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def _bundle(tmp_path: Path) -> Path:
    """A small bundle that passes the import's checks: a genome, a mapping
    file and a manifest with their checksums."""
    staging = tmp_path / "staging"
    (staging / "genomes").mkdir(parents=True)
    (staging / "genomes" / "12345.fasta").write_text(">seq1\nATCG\n")
    (staging / "mappings").mkdir()
    (staging / "mappings" / "abc_mappings.json").write_text("{}")
    checksums = {
        str(f.relative_to(staging)): _md5(f)
        for f in staging.rglob("*") if f.is_file()
    }
    manifest = {
        "version": "1.1",
        "created": "2026-01-01T00:00:00",
        "creation_date": "2026-01-01 00:00",
        "creator": "test",
        "checksums": checksums,
        "tool_versions": {
            "nextflow": "nextflow version 23.10.1.5891",
            "kraken2": "Kraken version 2.1.3",
            "makeblastdb": "makeblastdb: 2.14.0+",
            "datasets": "not found",
        },
        "container_runtime": None,
    }
    (staging / "manifest.json").write_text(json.dumps(manifest))
    bundle = tmp_path / "field_bundle.tar.gz"
    with tarfile.open(bundle, "w:gz") as tar:
        for item in sorted(staging.iterdir()):
            tar.add(str(item), arcname=item.name)
    return bundle


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "operator_notes.txt").write_text("kept")
    return home


def _tree(folder: Path) -> list:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


def _import(bundle: Path, home: Path, **kwargs):
    return BundleManager().import_bundle(
        str(bundle), kraken_db_path="", nanometa_home=str(home), **kwargs)


# -- the import ----------------------------------------------------------------

def test_a_copy_that_fails_leaves_the_marker(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    with patch.object(bundle_manager.shutil, "copytree",
                      side_effect=OSError(28, "No space left on device")):
        with pytest.raises(OSError):
            _import(bundle, home, holder="v2")
    marker = read_marker(home)
    assert marker == ImportMarker(
        bundle="field_bundle.tar.gz", started_at=marker.started_at,
        holder="v2")
    assert interrupted_import(home) == marker


def test_a_reverify_that_finds_a_mismatch_leaves_the_marker(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    real_copytree = shutil.copytree

    def _truncating_copytree(src, dst, *args, **kwargs):
        real_copytree(src, dst, *args, **kwargs)
        for f in Path(dst).rglob("*.fasta"):
            f.write_text(">seq1\nAT")  # a copy cut short

    with patch.object(bundle_manager.shutil, "copytree",
                      side_effect=_truncating_copytree):
        result = _import(bundle, home)
    assert result["success"] is False
    assert read_marker(home) is not None



def test_a_forced_import_that_completes_removes_the_marker(tmp_path):
    """With ``force`` the import carries on past a post-copy mismatch and
    finishes; the marker means an import that did not finish, so it goes,
    and the result states the mismatch."""
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    real_copytree = shutil.copytree

    def _truncating_copytree(src, dst, *args, **kwargs):
        real_copytree(src, dst, *args, **kwargs)
        for f in Path(dst).rglob("*.fasta"):
            f.write_text(">seq1\nAT")

    with patch.object(bundle_manager.shutil, "copytree",
                      side_effect=_truncating_copytree):
        result = _import(bundle, home, force=True)
    assert result["success"] is True
    assert any("AFTER copy" in w and "force=True" in w
               for w in result["warnings"])
    assert read_marker(home) is None
    assert interrupted_import(home) is None

def test_a_complete_import_removes_the_marker(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    result = _import(bundle, home)
    assert result["success"] is True
    assert not (home / MARKER_NAME).exists()

    # An earlier import that stopped partway is cleared by one that completes.
    write_marker(home, "earlier.tar.gz", "dash")
    assert interrupted_import(home) is not None
    result = _import(bundle, home)
    assert result["success"] is True
    assert read_marker(home) is None
    assert interrupted_import(home) is None


def test_a_cancel_before_the_first_write_writes_nothing(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    before = _tree(home)

    # During the extraction (asked per member) ...
    asked = []
    with pytest.raises(BundleCancelled):
        _import(bundle, home,
                cancelled=lambda: asked.append(1) or True)
    assert asked
    assert _tree(home) == before

    # ... and after the checks, before the first write.
    messages: list = []
    with pytest.raises(BundleCancelled):
        _import(bundle, home, progress_cb=messages.append,
                cancelled=lambda: IMPORT_CHECKING in messages)
    assert COPY_NOT_CANCELLABLE not in messages
    assert _tree(home) == before
    assert read_marker(home) is None


def test_a_cancel_after_the_first_write_is_ignored_and_the_import_completes(
        tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    messages: list = []
    result = _import(bundle, home, progress_cb=messages.append,
                     cancelled=lambda: COPY_NOT_CANCELLABLE in messages)
    assert result["success"] is True
    assert (home / "genomes" / "12345.fasta").exists()
    assert read_marker(home) is None


def test_the_import_reports_its_steps(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)
    messages: list = []
    result = _import(bundle, home, progress_cb=messages.append)
    assert result["success"] is True
    assert messages == [IMPORT_EXTRACTING, IMPORT_CHECKING,
                        COPY_NOT_CANCELLABLE, IMPORT_REVERIFYING]
    assert COPY_NOT_CANCELLABLE == (
        "Copying into this installation; this step cannot be cancelled.")


def test_a_progress_sink_that_raises_does_not_stop_the_import(tmp_path):
    bundle, home = _bundle(tmp_path), _home(tmp_path)

    def _broken(_message):
        raise RuntimeError("sink gone")

    assert _import(bundle, home, progress_cb=_broken)["success"] is True


# -- the marker ----------------------------------------------------------------

def test_the_marker_is_written_whole_and_cleared(tmp_path):
    write_marker(tmp_path, "b.tar.gz", "cli")
    data = json.loads((tmp_path / MARKER_NAME).read_text())
    assert data["bundle"] == "b.tar.gz" and data["holder"] == "cli"
    assert data["started_at"]
    # No temporary file is left beside it (macOS AppleDouble sidecars of a
    # non-HFS scratch volume aside).
    assert [p.name for p in tmp_path.iterdir()
            if not p.name.startswith("._")] == [MARKER_NAME]
    clear_marker(tmp_path)
    clear_marker(tmp_path)  # a second clear is harmless
    assert read_marker(tmp_path) is None


def _readiness_row(home: Path):
    """The "Bundle Import" rows of a full readiness check, the network and
    Nextflow probes (seconds each, unrelated to this row) left out."""
    with patch.object(ReadinessChecker, "_check_network_connectivity",
                      return_value=[]), \
            patch.object(ReadinessChecker, "_check_nextflow_version",
                         return_value=None):
        report = ReadinessChecker().check_readiness(
            {"kraken_db": ""}, nanometa_home=str(home), watchlist_entries=[])
    return [c for c in report.checks if c.name == "Bundle Import"]


def test_readiness_states_an_interrupted_import(tmp_path):
    assert _readiness_row(tmp_path) == []
    (tmp_path / MARKER_NAME).write_text(json.dumps({
        "bundle": "field_bundle.tar.gz",
        "started_at": "2026-12-09T14:03:27+01:00",
        "holder": "v2",
    }))
    rows = _readiness_row(tmp_path)
    assert len(rows) == 1
    row = rows[0]
    assert row.passed is False
    assert row.severity == Severity.CRITICAL
    assert row.message.startswith("An import of field_bundle.tar.gz started at ")
    assert row.message.endswith(
        " stopped partway; import the bundle again.")
    assert "2026-12-09" in row.message


def test_an_import_in_progress_is_not_interrupted(tmp_path):
    write_marker(tmp_path, "field_bundle.tar.gz", "v2")
    with preparation_lock(tmp_path, "v2", "Import bundle"):
        assert interrupted_import(tmp_path) is None
        assert _readiness_row(tmp_path) == []
    # Another preparation holding the lock does not hide it.
    with preparation_lock(tmp_path, "v2", "Export bundle"):
        assert interrupted_import(tmp_path) is not None
    assert len(_readiness_row(tmp_path)) == 1


@pytest.mark.parametrize("content", [
    "{not json", "", "[1, 2]", json.dumps({"bundle": 7}),
])
def test_an_unreadable_marker_is_still_stated(tmp_path, content):
    (tmp_path / MARKER_NAME).write_text(content)
    marker = read_marker(tmp_path)
    assert marker is not None
    assert marker.bundle == "unknown"
    assert interrupted_import(tmp_path) == marker
    rows = _readiness_row(tmp_path)
    assert len(rows) == 1 and rows[0].severity == Severity.CRITICAL
    assert "unknown" in rows[0].message
