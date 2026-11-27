"""Whether the browser tests skip, run or fail.

NANOMETA_E2E=1 means "these tests must run": with it set, anything the tests
need that is missing is an error that names the remedy, because a CI job that
skips every test exits 0 having tested nothing. Without it the tests skip.
Kept free of pytest and playwright imports so it is unit-testable.
"""

from typing import Tuple


def e2e_gate(env_value, *, playwright_importable: bool, built: bool) -> Tuple[str, str]:
    """Return ``(action, reason)``: action is "skip", "run" or "fail"."""
    if env_value != "1":
        return "skip", "set NANOMETA_E2E=1 to run the browser tests"
    if not playwright_importable:
        return "fail", ("NANOMETA_E2E=1 but playwright does not import: "
                        "pip install 'nanometa_live[e2e]' and run "
                        "python -m playwright install chromium")
    if not built:
        from nanometa_live.web import BUILD_COMMAND
        return "fail", f"NANOMETA_E2E=1 but the interface is not built: {BUILD_COMMAND}"
    return "run", ""
