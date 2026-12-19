""""Nothing to download" must not be said by a check that never ran.

`download_missing_genomes` is a background callback, so it cannot read the
WatchlistManager singleton (empty in the worker process). It instead reads the
`genome-status-data` store, which `update_genome_stats` populates in the main
process with the list of watchlist entries whose reference genome is absent.

The store starts unpopulated. The callback did:

    missing = missing_store if missing_store else []
    if not missing:
        ... "All genomes already downloaded" / green "Complete" badge

so an unpopulated store took the same branch as a genuinely empty one. Clicking
Download All before the statistics had loaded reported success having checked
nothing, and the operator went on to export a bundle with no genomes in it.
Reference genomes are what confirmatory validation aligns against, so the
first evidence would have been a validation that could not run, in the field.

Found 2026-07-29. Same shape as the ALL CLEAR, exported-report, failed-sample
and wizard-ready defects from this campaign: a surface stating a reassuring
conclusion it had not earned.

The store defaults to None and the callback distinguished the three states:
None (not computed -> "Unknown"), [] (computed, nothing missing ->
"Complete"), non-empty (download).

Since plan 4e (Task 6) the callback is the stage "Download reference
genomes" and reads the watchlist itself, so it no longer depends on the
Store at all; the tests below pin that, and the Store's None default, which
the statistics still rely on.
"""

from __future__ import annotations

from unittest.mock import patch

import dash
import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def download_fn():
    from nanometa_live.app.tabs import preparation_tab
    from tests.dash_test_utils import get_callback_fn

    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    preparation_tab.register_preparation_callbacks(app)
    return get_callback_fn(
        app, "genome-download-complete",
        input_contains="genome-download-all-request",
    )


class _Preparer:
    """Stands in for MobileLabPreparer and notes the entries it was given."""

    record = None
    entries = None

    def __init__(self, config, nanometa_home=None, progress_callback=None,
                 watchlist_entries=None):
        _Preparer.entries = watchlist_entries

    def run_stage(self, stage, **kwargs):
        return _Preparer.record


def _run(fn, snapshot, record, config=None):
    """Drive the callback with the stage answering ``record``; return the
    set_progress tuples it emitted."""
    _Preparer.record = record
    seen = []
    with patch(
        "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer",
        _Preparer,
    ):
        fn(lambda v: seen.append(v), 1,
           {"offline_mode": True} if config is None else config, snapshot)
    return seen


def _badge_text(progress_tuple):
    badge = progress_tuple[4]
    children = getattr(badge, "children", badge)
    return str(children)


def _log_text(progress_tuple):
    return " ".join(str(e) for e in progress_tuple[3])


class TestTheStageDecidesWhatIsMissing:
    """Since plan 4e Download Missing is the stage "Download reference
    genomes": it decides what is missing from the watchlist it is handed
    (the snapshot, or the project's state file when the snapshot was never
    hydrated), not from the statistics Store, so a never-computed Store can
    no longer be read as "nothing is missing"."""

    def test_the_worker_reads_the_watchlist_not_the_statistics_store(
            self, download_fn):
        import inspect
        from nanometa_live.app.tabs import preparation_tab

        source = inspect.getsource(preparation_tab)
        block = source[source.index("def download_missing_genomes"):]
        block = block[:block.index("return [datetime")]
        assert "missing_store" not in block
        from nanometa_live.core.workflow.preparation_records import (
            genomes_offline)
        snapshot = [{"taxid": 263, "name": "Francisella tularensis"}]
        _run(download_fn, snapshot, genomes_offline(1, []))
        assert _Preparer.entries == snapshot

    def test_a_genuinely_complete_set_reports_complete(self, download_fn):
        """Control: the real all-clear must survive."""
        from nanometa_live.core.workflow.preparation_records import (
            genomes_fetched)
        last = _run(download_fn, [{"taxid": 263}], genomes_fetched(0, 1),
                    config={})[-1]
        assert "Complete" in _badge_text(last)
        assert "are present" in _log_text(last)

    def test_offline_mode_states_what_the_bundle_lacks(self, download_fn):
        """Offline is a deliberate operator choice with its own message."""
        from nanometa_live.core.workflow.preparation_records import (
            genomes_offline)
        last = _run(download_fn, [{"taxid": 263}],
                    genomes_offline(0, ["Francisella tularensis"]))[-1]
        assert "Complete" not in _badge_text(last)
        assert "Francisella tularensis" in _log_text(last)
        assert "Offline mode" in _log_text(last)


class TestTheStoreDefaultCarriesTheDistinction:
    def test_the_store_starts_as_none_not_empty_dict(self):
        """The guard relies on the layout default being None."""
        import re
        import pathlib

        src = pathlib.Path(
            "nanometa_live/app/app.py"
        ).read_text()
        match = re.search(
            r"dcc\.Store\(id='genome-status-data', data=(\w+)\)", src
        )
        assert match, "store definition moved; update this test"
        assert match.group(1) == "None", (
            "the store must start as None so 'not computed' stays "
            "distinguishable from 'nothing missing'"
        )
