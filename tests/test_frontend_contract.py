"""Contract between the React app in frontend/ and the Python API."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import get_args

from nanometa_live.viewmodels.run import RunState
from nanometa_live.viewmodels.verdict import VerdictState

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
OPENAPI = ROOT / "docs" / "api" / "openapi-v1.json"


EXCLUDED_PARTS = {"test", "catalogue", "node_modules"}


def _scanned(src: Path, root: Path) -> list[Path]:
    """Files the fence reads: not under a `test`/`catalogue` directory, not a
    `*.test.ts(x)` file, not the generated schema."""
    files = []
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if EXCLUDED_PARTS & set(rel.parts[:-1]):
            continue
        if re.search(r"\.test\.tsx?$", path.name) or path.name == "schema.d.ts":
            continue
        files.append(path)
    return files


def _source_files() -> list[Path]:
    return _scanned(FRONTEND / "src", FRONTEND)


def test_the_walk_skips_by_path_part_and_test_suffix_only(tmp_path):
    names = [
        "LatestBatch.tsx", "useLatestRun.ts", "Attestation.tsx",
        "shell/x.test.tsx", "test/setup.ts", "catalogue/entries.tsx",
        "api/schema.d.ts",
    ]
    for n in names:
        f = tmp_path / "src" / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    scanned = {p.relative_to(tmp_path / "src").as_posix() for p in _scanned(tmp_path / "src", tmp_path / "src")}
    assert scanned == {"LatestBatch.tsx", "useLatestRun.ts", "Attestation.tsx"}


def test_generated_types_cover_every_api_path():
    paths = json.loads(OPENAPI.read_text())["paths"]
    text = (FRONTEND / "src/api/schema.d.ts").read_text()
    assert all(f'"{p}"' in text for p in paths)


def test_no_state_literal_in_component_code():
    literals = set(get_args(VerdictState)) | set(get_args(RunState))
    assert literals, "state types must expose literals"
    offenders = [
        (f.relative_to(FRONTEND).as_posix(), lit)
        for f in _source_files()
        for lit in sorted(literals)
        if re.search(rf"\b{lit}\b", f.read_text())
    ]
    assert offenders == []


def test_lock_file_is_committed_and_install_scripts_are_not_needed():
    lock = "frontend/package-lock.json"
    assert (ROOT / lock).exists()
    # check-ignore exits 1 when the path is not ignored, so it can be committed.
    ignored = subprocess.run(["git", "check-ignore", "-q", lock], cwd=ROOT)
    assert ignored.returncode == 1
    package = json.loads((FRONTEND / "package.json").read_text())
    lifecycle = {
        "preinstall", "install", "postinstall", "prepare", "prepublish",
        "prepublishOnly", "prepack", "postpack",
    }
    assert lifecycle.isdisjoint(package.get("scripts", {}))


def test_vite_writes_into_the_package():
    cfg = (FRONTEND / "vite.config.ts").read_text()
    assert "base: '/v2/'" in cfg
    assert "../nanometa_live/web/dist" in cfg
    assert "assetsDir: 'assets'" in cfg
