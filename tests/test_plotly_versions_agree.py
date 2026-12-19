"""The frontend draws the figures with the plotly.js that built them.

The Taxonomy figures are built by the Python plotly package and validated
against the plotly.js schema it bundles; the React interface draws the same
JSON with the plotly.js pinned in ``frontend/package-lock.json``. The two
versions must be equal (plan 3d, ruling 3), so that a figure Python accepts
is drawn by the version whose schema accepted it.
"""

import json
import os
import re
from pathlib import Path

import plotly

REPO = Path(__file__).resolve().parents[1]
LOCK = REPO / "frontend" / "package-lock.json"
HEADER = re.compile(r"plotly\.js v(\d+\.\d+\.\d+)")


def _python_bundled_version() -> str:
    path = os.path.join(os.path.dirname(plotly.__file__), "package_data",
                        "plotly.min.js")
    with open(path, encoding="utf-8") as handle:
        head = handle.read(512)
    match = HEADER.search(head)
    assert match, f"no plotly.js version in the header of {path}: {head[:120]!r}"
    return match.group(1)


def _frontend_locked_version() -> str:
    packages = json.loads(LOCK.read_text(encoding="utf-8"))["packages"]
    entry = packages.get("node_modules/plotly.js")
    assert entry is not None, f"{LOCK} has no node_modules/plotly.js entry"
    return entry["version"]


def test_frontend_plotly_js_is_the_version_python_plotly_bundles():
    assert _frontend_locked_version() == _python_bundled_version()


def test_package_json_pins_the_exact_version():
    spec = json.loads((REPO / "frontend" / "package.json").read_text(
        encoding="utf-8"))["dependencies"].get("plotly.js")
    assert spec == _python_bundled_version()
