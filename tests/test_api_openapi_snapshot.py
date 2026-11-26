"""The committed OpenAPI schema matches the one the code produces."""

import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_committed_schema_matches_the_code():
    sys.path.insert(0, str(ROOT / "scripts"))
    from dump_openapi import build_schema
    committed = json.loads((ROOT / "docs" / "api" / "openapi-v1.json").read_text())
    assert build_schema() == committed, (
        "The API changed. Run: python scripts/dump_openapi.py, review the "
        "difference, and commit docs/api/openapi-v1.json with the change.")


def test_every_path_is_under_v1():
    sys.path.insert(0, str(ROOT / "scripts"))
    from dump_openapi import build_schema
    assert all(p.startswith("/api/v1/") for p in build_schema()["paths"])
