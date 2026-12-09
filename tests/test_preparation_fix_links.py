"""The `/v2` readiness checklist's Fix links name real readiness checks.

`frontend/src/preparation/ReadinessList.tsx` points a failed readiness row at
the stage that addresses it (``FIX_STAGES``) or at the Configuration page
(``CONFIGURATION_ROW``) or the Deployment page (``DEPLOYMENT_ROW``), by the row's name as the readiness checker writes
it. A check renamed in `core/workflow/readiness_checker.py` would silently
lose its link; this test fails instead (Task 9 review).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from nanometa_live.core.workflow.preparation_records import PrepStage

ROOT = Path(__file__).resolve().parents[1]
READINESS_LIST = ROOT / "frontend" / "src" / "preparation" / "ReadinessList.tsx"
CHECKER = ROOT / "nanometa_live" / "core" / "workflow" / "readiness_checker.py"

_FIX_BLOCK = re.compile(r"const FIX_STAGES[^{]*\{(.*?)\n\}", re.S)
_ENTRY = re.compile(r"^\s*'([^']+)':\s*'(\w+)',?\s*$", re.M)
_CONFIGURATION_ROW = re.compile(r"^const CONFIGURATION_ROW = '([^']+)'", re.M)
_DEPLOYMENT_ROW = re.compile(r"^const DEPLOYMENT_ROW = '([^']+)'", re.M)


def _fix_links() -> tuple[dict[str, str], str]:
    source = READINESS_LIST.read_text(encoding="utf-8")
    block = _FIX_BLOCK.search(source)
    row = _CONFIGURATION_ROW.search(source)
    assert block is not None and row is not None, "the map was not found"
    return dict(_ENTRY.findall(block.group(1))), row.group(1)


def _check_names() -> set[str]:
    """The name each ``CheckResult(...)`` of the checker is built with (its
    first argument, or ``name=``), when it is a literal."""
    names = set()
    for node in ast.walk(ast.parse(CHECKER.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if called != "CheckResult":
            continue
        args = [a for a in node.args[:1]]
        args += [k.value for k in node.keywords if k.arg == "name"]
        names.update(a.value for a in args
                     if isinstance(a, ast.Constant) and isinstance(a.value, str))
    return names


def test_the_parsers_find_what_they_check():
    """A fence that reads nothing passes for nothing."""
    stages, row = _fix_links()
    assert len(stages) >= 5
    assert row
    assert len(_check_names()) >= 10


def test_each_fix_link_key_is_a_check_the_checker_writes():
    stages, row = _fix_links()
    names = _check_names()
    assert sorted(set(stages) - names) == []
    assert row in names


def test_the_deployment_row_is_a_check_the_checker_writes():
    row = _DEPLOYMENT_ROW.search(READINESS_LIST.read_text(encoding="utf-8"))
    assert row is not None, "DEPLOYMENT_ROW was not found"
    assert row.group(1) in _check_names()


def test_each_fix_link_points_at_a_stage():
    stages, _row = _fix_links()
    assert set(stages.values()) <= {s.value for s in PrepStage}
