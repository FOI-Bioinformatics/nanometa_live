"""Wall-clock budgets of the browser tests.

A budget states how fast a step is on the machines the application runs on,
and it is measured there. A shared CI runner (four CPUs, two test workers,
each with a server and a browser) is not such a machine: on PR #104 it missed
budgets that this laptop meets (4.1 s against 3 s for a page to follow an
acknowledgement, 363 ms against 300 ms for a Taxonomy redraw at 96 samples).

With ``NANOMETA_E2E_BUDGETS=report``, which the CI job sets, a missed budget
is a ``BudgetMissed`` warning and the test goes on; otherwise it fails as an
assertion. Bounds that tell two behaviours apart (a refusal answered at once
rather than after a wait, a change followed through its event rather than the
idle poll) are not budgets and stay assertions.

Kept free of pytest and playwright imports so it is unit-testable.
"""

import os
import warnings

REPORT_ENV = "NANOMETA_E2E_BUDGETS"


class BudgetMissed(UserWarning):
    """A wall-clock budget was missed in report mode."""


def check_budget(ok: bool, detail) -> None:
    """Fail unless ``ok``; in report mode, warn instead. ``detail`` is what
    an assertion message would be (the measured values)."""
    if ok:
        return
    if os.environ.get(REPORT_ENV) == "report":
        warnings.warn(f"budget missed: {detail}", BudgetMissed, stacklevel=2)
        return
    raise AssertionError(detail)
