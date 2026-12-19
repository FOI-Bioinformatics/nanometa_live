"""The Dashboard's three quality notions and the general alerts' thresholds,
pinned as the port carries them over (parity rows DASH-16, DASH-39 and
DASH-41; DASH-38 and DASH-42 name the open question for the project owner).

Nothing here is a new rule. Each test states one value Dash showed before
plan 3b and both interfaces show now, so that a change to any of them is a
decision taken on purpose and not a side effect of a port.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from nanometa_live.app.tabs import dashboard_helpers as dh
from nanometa_live.core.utils.alert_engine import (
    PASS_RATE_FROM_GRADE, AlertEngine,
)
from nanometa_live.viewmodels import dashboard as dv
from tests.test_viewmodels_dashboard import write_tree

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    loader_utils.clear_all_loader_caches()
    invalidate_sample_cache()
    yield
    loader_utils.clear_all_loader_caches()
    invalidate_sample_cache()


# --------------------------------------------------------------------------- #
# DASH-16: the alert engine's thresholds
# --------------------------------------------------------------------------- #

def test_the_alert_thresholds_are_the_ones_the_checklist_states():
    assert AlertEngine().alert_rules == {
        "quality": {"critical_pass_rate": 40, "warning_pass_rate": 55,
                    "critical_classified": 20, "warning_classified": 40},
        "data": {"min_reads_per_sample": 100, "stalled_time_minutes": 15,
                 "low_yield_threshold": 1000},
        "system": {"max_error_count": 5, "max_pending_files": 50},
    }


# --------------------------------------------------------------------------- #
# DASH-39: the Sample Quality card is the folder's, not the sample's
# --------------------------------------------------------------------------- #

def test_the_quality_card_is_the_same_for_every_sample(tmp_path):
    """Three samples with mean Q 17.3, 17.4 and 17.5 (NanoPlot): the card
    is one figure for the folder whichever sample is selected."""
    samples = ["barcode01", "barcode02", "barcode03"]
    results = write_tree(tmp_path, samples, qc="nanoplot")
    cards = {
        s: dv.gather_dashboard(config={}, sample=s, main_dir=str(results),
                               running=False, run_started_at=None).quality
        for s in [None, *samples]
    }
    assert len(set(cards.values())) == 1
    assert cards[None] == dv.gather_quality(str(results))
    assert cards[None].mean_q_text.startswith("Q17.")


# --------------------------------------------------------------------------- #
# DASH-40: the table's grade is the unclassified share, not a read quality
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("share,status,grade", [
    (0.10, "complete", "good"), (0.29, "complete", "good"),
    (0.30, "needs_review", "fair"), (0.49, "needs_review", "fair"),
    (0.50, "issue", "poor"), (0.90, "issue", "poor"),
])
def test_the_table_grade_cuts_at_30_and_50_percent_unclassified(
        tmp_path, share, status, grade):
    """The grade and the status follow one cut of the unclassified share;
    the samples' NanoPlot mean Q (17.3) plays no part."""
    from nanometa_live.viewmodels.samples import SampleInfo
    results = write_tree(tmp_path, ["barcode01"], qc="nanoplot",
                         shares={"barcode01": share})
    (row,) = dv.build_sample_table(
        config={}, main_dir=str(results),
        samples=[SampleInfo(name="barcode01", display_name="barcode01",
                            has_output=True, negative_control=False)])
    assert (row.status, row.grade) == (status, grade)


# --------------------------------------------------------------------------- #
# DASH-41: the alerts' two estimates
# --------------------------------------------------------------------------- #

def _score(qc, nanoplot, frame=None):
    with patch.object(dh, "get_qc_stats", return_value=qc), \
         patch.object(dh, "load_nanoplot_stats", return_value=nanoplot):
        return dh._estimate_quality_score("/nonexistent",
                                          frame if frame is not None
                                          else pd.DataFrame())


@pytest.mark.parametrize("mean_q,score", [
    (20.0, 100), (25.0, 100), (15.0, 85), (17.0, 91), (10.0, 70),
    (12.0, 76), (8.0, 56), (3.0, 30),
])
def test_the_run_wide_score_scales_the_nanoplot_mean_q(mean_q, score):
    """Q10 is 70, Q15 85, Q20 100 (N50 between 1 and 5 kb: no adjustment)."""
    assert _score({"source": "nanoplot"},
                  {"mean_read_quality": mean_q,
                   "read_length_n50": 2_000}) == score


def test_the_run_wide_score_takes_the_seqkit_q20_share_first():
    assert _score({"source": "seqkit", "q20_percent": 66.4},
                  {"mean_read_quality": 20.0,
                   "read_length_n50": 2_000}) == 66


@pytest.mark.parametrize("n50,unclassified,adjusted", [
    (6_000, 0, 81), (500, 0, 66), (2_000, 60, 71), (2_000, 80, 66),
])
def test_the_run_wide_score_is_adjusted_for_n50_and_the_unclassified_share(
        n50, unclassified, adjusted):
    frame = pd.DataFrame({"name": ["root", "unclassified"],
                          "reads": [100 - unclassified, unclassified]})
    assert _score({"source": "nanoplot"},
                  {"mean_read_quality": 12.0, "read_length_n50": n50},
                  frame) == adjusted


def test_each_table_grade_is_handed_to_the_engine_as_its_pass_rate(
        monkeypatch, tmp_path):
    seen = {}

    def generate_alerts(status, samples, *args, **kwargs):
        seen["samples"] = samples
        return []

    monkeypatch.setattr(dh, "get_alert_engine",
                        lambda: SimpleNamespace(generate_alerts=generate_alerts))
    monkeypatch.setattr(dh, "_get_active_watchlist_entries", lambda c: [])
    grades = {"a": "Excellent", "b": "Good", "c": "Fair", "d": "Poor",
              "e": "--"}
    dh._generate_alerts(
        {}, str(tmp_path / "none"), {},
        [{"sample": s, "reads": "500", "quality": g, "status": "complete"}
         for s, g in grades.items()],
        taxid_to_samples={})
    by_name = {s["name"]: s for s in seen["samples"]}
    assert {s: by_name[s]["pass_rate"] for s in grades} == {
        "a": 95, "b": 80, "c": 65, "d": 40, "e": 100}
    assert {by_name[s]["pass_rate_source"] for s in grades} == {
        PASS_RATE_FROM_GRADE}


# --------------------------------------------------------------------------- #
# DASH-61: the status the tiles, the table and the alerts read is small
# --------------------------------------------------------------------------- #

#: Bound for the status cache Store at 96 samples. Measured on 2026-11-29 on
#: a generated tree of 96 barcodes: 1,766 bytes, 1,263 of them sample names.
STATUS_CACHE_BUDGET = 4_096


def test_the_status_cache_at_96_samples_carries_names_not_rows(
        monkeypatch, tmp_path):
    """The cache is shipped to the browser on every change; it holds the
    run-wide figures, the folder, the sample names and five status fields.
    Per-sample rows (the table's) are built by the view, not carried here."""
    import json
    import uuid
    from unittest.mock import MagicMock

    from nanometa_live.app.tabs import dashboard_tab as dash_mod
    from nanometa_live.app.tabs.dashboard_tab import (
        register_dashboard_callbacks,
    )
    from nanometa_live.core.utils.sample_detector import get_available_samples
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from tests.organism_trees import write_results_tree

    samples = [f"barcode{i:02d}" for i in range(1, 97)]
    results = write_results_tree(tmp_path / "a", samples, 60, 8, 3)
    app = make_callback_app(register_dashboard_callbacks)
    fn = get_callback_fn(app, "dashboard-overall-status-cache")
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    available = get_available_samples(str(results))
    with patch.object(dash_mod, "ctx", fake):
        cache = fn(f"fp-{uuid.uuid4()}", 0, None,
                   {"results_output_directory": str(results)},
                   {"running": True}, available, None)[0]
    assert len(available) == 97          # "All Samples" and the 96
    assert len(json.dumps(cache)) <= STATUS_CACHE_BUDGET
    assert cache["_available_samples"] == available
    assert all(isinstance(s, str) for s in cache["_available_samples"])
    others = {k: v for k, v in cache.items()
              if k not in ("_available_samples", "_status")}
    assert all(v is None or isinstance(v, (str, int, float, bool))
               for v in others.values()), others
