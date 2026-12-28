"""Fence: the verdict is decided by select_verdict, reached only through gather_verdict.

The Dash verdict banner and the API's state hub both obtain the verdict
from ``gather_verdict`` (``nanometa_live/viewmodels/verdict.py``), which is
the only caller of ``select_verdict``. A second caller, or an API module
reading the dashboard helpers directly, could let two screens disagree
about a detection. The scan is static (``ast``), so a mention in a comment
or docstring does not count, while a call through an alias or an attribute
does.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "nanometa_live"
GATHER_MODULE = "nanometa_live/viewmodels/verdict.py"
DEFINING_MODULE = "nanometa_live/app/tabs/dashboard_helpers.py"
HELPERS = "nanometa_live.app.tabs.dashboard_helpers"


def _modules(root: Path):
    for path in sorted(root.rglob("*.py")):
        yield path.relative_to(root.parent).as_posix(), ast.parse(path.read_text())


def select_verdict_uses(root: Path):
    """``(module, line)`` for every call or import of ``select_verdict``."""
    found = []
    for rel, tree in _modules(root):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = (func.id if isinstance(func, ast.Name)
                        else func.attr if isinstance(func, ast.Attribute)
                        else None)
                if name == "select_verdict":
                    found.append((rel, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                if any(a.name == "select_verdict" for a in node.names):
                    found.append((rel, node.lineno))
    return found


def helper_imports(root: Path):
    """``(module, line)`` for every import of the dashboard helpers module."""
    found = []
    for rel, tree in _modules(root):
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == HELPERS or (
                        node.module == "nanometa_live.app.tabs"
                        and any(a.name == "dashboard_helpers" for a in node.names)):
                    found.append((rel, node.lineno))
            elif isinstance(node, ast.Import):
                if any(a.name == HELPERS for a in node.names):
                    found.append((rel, node.lineno))
    return found


def test_only_gather_verdict_calls_select_verdict():
    uses = select_verdict_uses(PACKAGE)
    # Not vacuous: the one sanctioned call and its import are found.
    assert {rel for rel, _ in uses} >= {GATHER_MODULE}
    stray = [(rel, line) for rel, line in uses
             if rel not in (GATHER_MODULE, DEFINING_MODULE)]
    assert stray == [], (
        "select_verdict is called or imported outside gather_verdict; "
        "obtain the verdict through nanometa_live.viewmodels.verdict: "
        f"{stray}")
    # The defining module only defines it; it does not call it.
    assert not [u for u in uses if u[0] == DEFINING_MODULE]


def test_the_api_does_not_import_the_dashboard_helpers():
    found = helper_imports(PACKAGE / "api")
    assert found == [], (
        "nanometa_live/api imports the dashboard helpers; go through "
        f"nanometa_live.viewmodels instead: {found}")


def test_the_scan_detects_a_second_caller(tmp_path):
    pkg = tmp_path / "nanometa_live"
    (pkg / "api").mkdir(parents=True)
    (pkg / "api" / "extra.py").write_text(
        "from nanometa_live.app.tabs.dashboard_helpers import select_verdict as sv\n"
        "from nanometa_live.app.tabs import dashboard_helpers\n"
        "dashboard_helpers.select_verdict(has_config=False)\n"
        "# select_verdict( in a comment does not count\n")
    assert [line for _, line in select_verdict_uses(pkg)] == [1, 3]
    assert [line for _, line in helper_imports(pkg / "api")] == [1, 2]
