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


def _source_files(exclude: tuple[str, ...] = ()) -> list[Path]:
    """Files under frontend/src, skipping any whose path contains an excluded part."""
    files = []
    for path in (FRONTEND / "src").rglob("*"):
        if not path.is_file() or "node_modules" in path.parts:
            continue
        rel = path.relative_to(FRONTEND).as_posix()
        if any(part in rel for part in exclude):
            continue
        files.append(path)
    return files


def test_generated_types_cover_every_api_path():
    paths = json.loads(OPENAPI.read_text())["paths"]
    text = (FRONTEND / "src/api/schema.d.ts").read_text()
    assert all(f'"{p}"' in text for p in paths)


def test_no_state_literal_in_component_code():
    literals = set(get_args(VerdictState)) | set(get_args(RunState))
    assert literals, "state types must expose literals"
    offenders = [
        (f.relative_to(FRONTEND).as_posix(), lit)
        for f in _source_files(exclude=("test", "catalogue", ".test.", "schema.d.ts"))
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
    assert not any("install" in name for name in package.get("scripts", {}))


def test_vite_writes_into_the_package():
    cfg = (FRONTEND / "vite.config.ts").read_text()
    assert "base: '/v2/'" in cfg
    assert "../nanometa_live/web/dist" in cfg
    assert "assetsDir: 'assets'" in cfg
