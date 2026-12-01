"""Record Dash's Start decisions as the oracle of the start plan.

Run once, before plan 4a's start plan changed any Dash run-control code
(Task 5), from the repository root::

    python tests/fixtures/run_control_oracle/record_oracle.py

It records, over the scenarios of ``tests/run_control_scenarios.py``:

- ``start``: for each first-Start scenario, what ``start_or_prompt_stop``
  returns: the toast, whether the collision dialog opens, the dialog's body
  as its texts in document order, the pending Store value, and the
  ``start_async`` call and the configuration given to the backend;
- ``decision``: for each collision-dialog scenario, what
  ``handle_collision_choice`` returns for the button pressed: the toast,
  whether the dialog closes, and the ``start_async`` call;
- ``body``: ``render_collision_body`` as texts for every combination of its
  sections (run record, input, watchlist, settings, mode).

Folder paths are written as ``<root>``. Task 3 of plan 4a had already moved
the archive into the start transition; this records the code as it stood
after that task. Do not run it again after Task 7, which makes Dash decide
through the start plan: the record would then compare the plan with itself.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE.parents[1]))

from dash import Dash, no_update  # noqa: E402

from nanometa_live.app.callbacks import register_core_callbacks  # noqa: E402
from nanometa_live.app.components.collision_modal import render_collision_body  # noqa: E402
from tests.dash_test_utils import ctx_with, get_callback_fn  # noqa: E402
from tests.run_control_scenarios import (  # noqa: E402
    DECISION_CASES, ROOT_TOKEN, START_CASES, body_cases, decision_button,
    decision_case, start_case,
)

ORACLE = HERE / "oracle.json"


def texts(node):
    """The texts of a component tree in document order."""
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in texts(child)]
    return texts(getattr(node, "children", None))


def _value(value):
    return None if value is no_update else value


def _callbacks(backend):
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_core_callbacks(app, backend)
    start = get_callback_fn(app, "collision-decision-pending.data")
    decide = get_callback_fn(app, "collision-modal.is_open",
                             input_contains="collision-resume-btn")
    return start, decide


def record_start(name, root):
    config, readiness, backend = start_case(name, root)
    start, _ = _callbacks(backend)
    out = start(1, config, {"running": False}, readiness)
    notif, app_config, _stop, opened, body, pending, status = out
    return {
        "toast": _value(notif),
        "collision_open": _value(opened) is True,
        "body": texts(_value(body)),
        "pending": _value(pending),
        "start_calls": backend.start_calls,
        "backend_outdir": (backend.config or {}).get("results_output_directory"),
        "app_config_outdir": (_value(app_config) or {}).get(
            "results_output_directory"),
        "optimistic_running": (_value(status) or {}).get("running"),
    }


def record_decision(name, root):
    config, pending, backend = decision_case(name, root)
    _, decide = _callbacks(backend)
    button = decision_button(name)
    clicks = {"collision-archive-btn": (1, None, None),
              "collision-resume-btn": (None, 1, None),
              "collision-cancel-btn": (None, None, 1)}[button]
    with ctx_with(button):
        if name == "no_folder":
            with patch("nanometa_live.app.utils.outdir_resolution."
                       "resolve_run_outdir", return_value=""):
                out = decide(*clicks, pending, config, {"running": False})
        else:
            out = decide(*clicks, pending, config, {"running": False})
    is_open, notif, app_config, _status = out
    return {
        "button": button,
        "pending": pending,
        "toast": _value(notif),
        "dialog_open": _value(is_open),
        "start_calls": backend.start_calls,
        "backend_outdir": (backend.config or {}).get("results_output_directory"),
    }


def main():
    out = {"start": {}, "decision": {}, "body": {}}
    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.realpath(tmp)
        for name in START_CASES:
            out["start"][name] = record_start(name, os.path.join(root, "start"))
        for name in DECISION_CASES:
            out["decision"][name] = record_decision(
                name, os.path.join(root, "decision"))
        text = json.dumps(out).replace(root, ROOT_TOKEN)
    out = json.loads(text)
    for name, kwargs in body_cases():
        out["body"][name] = texts(render_collision_body(**kwargs))
    ORACLE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"wrote {ORACLE}: {len(out['start'])} start, "
          f"{len(out['decision'])} decision, {len(out['body'])} body cases")


if __name__ == "__main__":
    main()
