"""Tests for the on-demand validation callback after its conversion to a
background callback (P1 background-callback audit finding).

The Organisms-tab "Validate" button shells out to BLAST/minimap2/nextflow for
minutes; it now runs in a DiskcacheManager worker. It has no Python-singleton
side effect -- the results are the files the pipeline published, which every
page reads -- so it is a plain background callback (no separate finalize). These tests cover the pure result helpers, that the
callback is registered background, and its success/failure/no-data branches.
"""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.callback

from dash_test_utils import get_callback_fn, make_callback_app
from nanometa_live.app.tabs.main_tab import register_main_callbacks
from nanometa_live.app.tabs.main_tab_helpers import (
    line_figures, render_validation_results_card,
)
from nanometa_live.core.workflow.on_demand_validator import (
    FailedPart, ResultLine, ValidationCancelled, ValidationFailed, ValidationOutcome,
    ValidationTarget)


def _outcome(*lines):
    """A validation's outcome; a line is (sample, validated, total)."""
    return ValidationOutcome(562, "E. coli", "blast", tuple(
        ResultLine(sample, "blast", "confirmed", validated, total,
                   98.5 if validated else None)
        for sample, validated, total in lines))


def _result(rate=92.0, level="validated"):
    return SimpleNamespace(
        success=True, level=level, validation_rate=rate, validated_reads=100,
        extracted_reads=110, avg_identity=98.5, total_classified_reads=1000,
        error_message="",
    )


@pytest.fixture
def app():
    return make_callback_app(register_main_callbacks)


def _spec(app):
    for cb_id, spec in app.callback_map.items():
        if "validation-results-section.children" in cb_id and \
                "on-demand-validation-request" in str(spec.get("inputs")):
            return spec
    raise AssertionError("validation callback not found")


class TestValidationResultHelpers:
    def test_card_shows_rate_and_verified_badge(self):
        card = render_validation_results_card(_result(rate=92.0))
        s = str(card)
        assert "92.0%" in s and "Validation Results" in s and "BLAST Verified" in s

    @pytest.mark.parametrize("status,validated,total,label,colour", [
        ("confirmed", 92, 100, "BLAST Verified", "success"),
        ("partial", 60, 100, "Partial Match", "warning"),
        ("partial", 5, 5, "Partial Match", "warning"),
        ("low", 10, 100, "Low Match", "danger")])
    def test_card_badge_is_the_results_status(self, status, validated, total,
                                              label, colour):
        """Not its rate: 5 of 5 reads read "BLAST Verified" here and Partial
        on the Validation page (ruling R19)."""
        card = str(render_validation_results_card(line_figures(ResultLine(
            "barcode01", "blast", status, validated, total, 98.0))))
        assert label in card and f"color='{colour}'" in card


class TestOnDemandValidationCallback:
    def _fn(self, app):
        return get_callback_fn(
            app, "validation-results-section.children",
            input_contains="on-demand-validation-request",
        )

    def _results_dir(self, tmp_path):
        r = tmp_path / "results"
        (r / "kraken2").mkdir(parents=True)
        (r / "kraken2" / "sample.kraken2").write_text("x")
        return r

    def test_registered_as_background(self, app):
        assert _spec(app).get("background"), \
            "run_on_demand_validation must be a background callback"

    def _run(self, app, tmp_path, sample="all", progress=None, **validate):
        """The worker's answer when the engine answers ``validate`` (a
        ``return_value`` or a ``side_effect``), and the engine's mock."""
        results = self._results_dir(tmp_path)
        validator = MagicMock()
        validator.validate.configure_mock(**validate)
        with patch(
            "nanometa_live.core.workflow.on_demand_validator.OnDemandValidator",
            return_value=validator,
        ):
            return self._fn(app)(
                progress or MagicMock(), 1,
                {"taxid": 562, "name": "E. coli", "sample": sample},
                {"results_output_directory": str(results),
                 "data_dir": str(tmp_path / "data")}, "blast",
            ), validator

    def test_success_renders_card(self, app, tmp_path):
        out, validator = self._run(
            app, tmp_path, return_value=_outcome(("barcode01", 92, 100)))
        # 8-tuple; [3]=results card, [4]=section style
        assert "Validation Results" in str(out[3]) and "92.0%" in str(out[3])
        assert out[4] == {"display": "block"}
        # What the engine was asked: the row, all samples, no entry (the
        # dialog names none yet), and the lock's own cancel request.
        (target, _config), asked = validator.validate.call_args
        assert target == ValidationTarget(562, "E. coli", "blast")
        assert asked["held"].holder == "dash"
        assert asked["cancelled"] == asked["held"].cancel_asked

    def test_a_failed_check_is_stated_beside_the_result(self, app, tmp_path):
        """The sample in view is the one that failed; what is shown is
        another's, and must not pass for it."""
        out, _ = self._run(
            app, tmp_path, sample="barcode01",
            return_value=replace(_outcome(("barcode02", 92, 100)),
                                 failed=(FailedPart("barcode01", "blast"),)))
        for text in (out[1], str(out[2])):
            assert "failed" in text and "barcode01 (BLAST)" in text
        assert "in barcode02" in str(out[2])

    def test_the_engines_steps_are_streamed(self, app, tmp_path):
        progress = MagicMock()

        def validate(_target, _config, *, say, **_kwargs):
            say("Running the pipeline...")
            return _outcome(("barcode01", 92, 100))

        self._run(app, tmp_path, progress=progress, side_effect=validate)
        progress.assert_called_once_with(("Running the pipeline...",))

    @pytest.mark.parametrize("sample, rate", [
        ("barcode01", 50.0),      # the sample in view
        ("barcode09", 90.0),      # it has no result: the deepest
        ("All Samples", 90.0),
    ])
    def test_the_result_shown_is_the_sample_in_view_else_the_deepest(
            self, app, tmp_path, sample, rate):
        out, _ = self._run(app, tmp_path, sample=sample, return_value=_outcome(
            ("barcode01", 10, 20), ("barcode02", 180, 200)))
        assert f"{rate}%" in str(out[3])

    def test_a_result_without_a_total_is_stated_without_a_rate(
            self, app, tmp_path):
        out, _ = self._run(app, tmp_path,
                           return_value=_outcome(("barcode01", 12, None)))
        assert out[1] == ("Validation complete: 12 of -- reads validated in "
                          "barcode01")
        assert out[3] == []

    def test_a_validation_without_a_result_is_no_success(self, app, tmp_path):
        out, _ = self._run(app, tmp_path, return_value=_outcome())
        assert "gave no result for E. coli" in out[1]
        assert out[0] == 0 and out[3] == []

    def test_a_cancelled_validation_is_stated(self, app, tmp_path):
        out, _ = self._run(app, tmp_path, side_effect=ValidationCancelled())
        assert "cancelled" in out[1] and out[5] == {"display": "inline-block"}

    def test_missing_kraken_output_reports_error(self, app, tmp_path):
        results = tmp_path / "results"
        results.mkdir()  # no kraken2/ dir -> no per-read output
        out = self._fn(app)(
            MagicMock(), 1,
            {"taxid": 562, "name": "x", "sample": "all"},
            {"results_output_directory": str(results)}, "blast",
        )
        assert "not found" in str(out[1]).lower()

    def test_validation_failure_reports_error(self, app, tmp_path):
        out, _ = self._run(app, tmp_path, side_effect=ValidationFailed("boom"))
        assert out[1] == "Validation failed: boom"
        assert out[5] == {"display": "inline-block"}
