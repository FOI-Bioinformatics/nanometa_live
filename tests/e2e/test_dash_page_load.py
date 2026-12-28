"""What opening a Dash page starts, counted on the server (ruling R28 of plan
4g; the rule itself is ``tests/test_no_worker_at_page_load.py``)."""

from collections import Counter

import pytest

from nanometa_live.app.utils.background_manager import ReapingDiskcacheManager
from nanometa_live.app.utils.remote_gate import (
    READ_ONLY_BACKGROUND_JOBS, changing_job_names)

from .test_v2_on_demand import (
    DASH_START, _open_dash_dialog, _open_dash_organisms)
from .test_v2_deployment import _expect

pytestmark = pytest.mark.e2e

#: Records every dialog that opens, also one that closes again at once.
WATCH_DIALOGS = """
window.dialogsOpened = [];
new MutationObserver(() => {
  for (const modal of document.querySelectorAll('.modal.show')) {
    const title = modal.querySelector('.modal-title')?.innerText ?? '(no title)';
    if (!window.dialogsOpened.includes(title)) window.dialogsOpened.push(title);
  }
}).observe(document, { childList: true, subtree: true, attributes: true });
"""


def test_opening_a_dash_page_starts_only_the_read_only_workers(
        on_demand, context, monkeypatch):
    """The two pages' views and the two start-up questions; no job that
    changes something, and no dialog opens by itself."""
    started = []
    original = ReapingDiskcacheManager.call_job_fn

    def record(self, key, job_fn, *args, **kwargs):
        started.append(job_fn.__nanometa_job__)
        return original(self, key, job_fn, *args, **kwargs)

    monkeypatch.setattr(ReapingDiskcacheManager, "call_job_fn", record)
    server = on_demand.serve(full_dash=True)
    dash = context.new_page()
    dash.add_init_script(WATCH_DIALOGS)
    _open_dash_organisms(dash, server)
    dash.wait_for_timeout(5_000)        # past the start-up callbacks
    assert dash.evaluate("window.dialogsOpened") == []
    count = Counter(name.rsplit(".", 1)[1] for name in started)
    print(f"\nWORKERS at a page load: {dict(count)}")
    assert changing_job_names(started) == set()
    assert set(count) == {
        "update_main_results", "update_qc_stats", "check_internet_on_startup",
        "populate_pipeline_branch_options"}
    assert set(started) <= set(READ_ONLY_BACKGROUND_JOBS)
    # Validate can be started at once: no worker holds its controls.
    _open_dash_dialog(dash)
    _expect()(dash.locator(DASH_START)).to_be_enabled()
