"""Tests for preparation_tab pure helpers + the simple sync callbacks.

The heavy background callbacks (run_preparation/export_bundle) are not exercised
here; these cover the result-banner builder, the export pre-flight guard, and the
visibility/offline sync callbacks.
"""

import pytest
from dash import Dash
import dash_bootstrap_components as dbc

from nanometa_live.app.tabs.preparation_stage_runs import build_prep_result
from nanometa_live.app.tabs.preparation_tab import (
    _export_preflight,
    register_preparation_callbacks,
)
from dash_test_utils import get_callback_fn


def _records(**levels):
    """One record per stage, done unless ``levels`` names another level
    (stage value -> (level, sentence, details))."""
    from nanometa_live.core.workflow.preparation_records import (
        STAGE_LABELS, PrepStage, make_record)
    out = []
    for stage in PrepStage:
        level, sentence, details = levels.get(
            stage.value, ("done", f"{STAGE_LABELS[stage]}: done.", ()))
        counts = {}
        if stage is PrepStage.DOWNLOAD_GENOMES:
            counts = {"fetched": 3, "failed": len(details), "present": 0}
        if stage is PrepStage.BUILD_BLAST_DBS:
            counts = {"built": 11, "present": 24, "failed": 0}
        out.append(make_record(stage, level, sentence, details, counts))
    return out


# --------------------------------------------------------------------------- #
# build_prep_result (the records of a run, F7)
# --------------------------------------------------------------------------- #

def test_build_prep_result_failure_banner():
    from nanometa_live.core.workflow import preparation_records as records
    from nanometa_live.core.workflow.preparation_records import PrepStage
    alert = build_prep_result([records.failed(PrepStage.VERIFY_DB, "disk full")])
    assert alert.color == "danger"
    assert "disk full" in str(alert)


def test_build_prep_result_clean_success():
    alert = build_prep_result(_records())
    assert alert.color == "success"
    assert "complete" in str(alert).lower()
    assert "3 genomes" in str(alert)


def test_build_prep_result_reports_ready_not_just_newly_built():
    # Regression: the genome manager auto-builds DBs on scan, so during a fresh
    # prep most DBs are already present by the time the prep's own batch runs.
    # The banner must report TOTAL ready (built + present), not just this run's
    # builds -- the old message showed "11 built" when all 35 existed.
    text = str(build_prep_result(_records()))
    assert "35 BLAST DBs ready" in text
    assert "11 built now" in text and "24 already present" in text


def test_build_prep_result_completed_with_warnings():
    alert = build_prep_result(_records(download_genomes=(
        "warnings", "1 reference genome(s) could not be downloaded",
        ("genome X",))))
    assert alert.color == "warning"
    assert "warning" in str(alert).lower()
    assert "genome X" in str(alert)


# --------------------------------------------------------------------------- #
# _export_preflight
# --------------------------------------------------------------------------- #

def test_export_preflight_empty_directory():
    alert = _export_preflight("", {}, False)
    assert alert.color == "warning"


def test_export_preflight_nonexistent_directory():
    alert = _export_preflight("/no/such/dir/xyz", {}, False)
    assert alert.color == "danger"
    assert "does not exist" in str(alert)


def test_export_preflight_valid_directory_passes(tmp_path):
    # Writable, existing dir with (almost certainly) enough space -> None.
    assert _export_preflight(str(tmp_path), {}, False) is None


# --------------------------------------------------------------------------- #
# simple sync callbacks
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def prep_app():
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP], suppress_callback_exceptions=True)
    register_preparation_callbacks(app)
    return app


def test_toggle_prewarm_visibility(prep_app):
    fn = get_callback_fn(prep_app, "prewarm-wrapper")
    assert fn("conda") == {}
    assert fn("docker") == {"display": "none"}
    assert fn(None) == {}  # defaults to conda


def test_render_offline_notice(prep_app):
    fn = get_callback_fn(prep_app, "prep-offline-notice")
    assert fn({}) is None
    assert fn({"offline_mode": False}) is None
    alert = fn({"offline_mode": True})
    assert alert is not None
    assert "Offline mode is on" in str(alert)
