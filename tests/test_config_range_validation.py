"""Server-side range validation in ``apply_config_changes``.

The numeric Configuration inputs carry browser-level ``min``/``max``, but
those are advisory only -- a programmatic post or devtools edit can submit
out-of-range values. ``apply_config_changes`` therefore re-validates the
bounds server-side and returns a danger toast listing every offending
field. These tests invoke the unwrapped callback with one field out of
range at a time and assert the matching message is surfaced.
"""

from __future__ import annotations

import dash

from nanometa_live.app.tabs.config_tab import register_config_callbacks
from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
from tests.dash_test_utils import get_callback_fn, hold_config


_AMPLICON_FIELD_IDS = [
    "chopper-minlength-input",
    "chopper-quality-input",
    "filtlong-minlength-input",
    "validation-identity-input",
    "kraken2-confidence-input",
    "minimap2-min-mapq-input",
]


def _apply_callback():
    """Register callbacks and return the unwrapped apply_config_changes fn."""
    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    register_config_callbacks(app, backend_manager=None)
    for spec in app.callback_map.values():
        state_ids = [
            (s.get("id") if isinstance(s, dict) else getattr(s, "component_id", None))
            for s in (spec.get("state", []) or [])
        ]
        if all(f in state_ids for f in _AMPLICON_FIELD_IDS):
            fn = spec["callback"]
            return getattr(fn, "__wrapped__", fn)
    raise AssertionError("apply_config_changes callback not found")


def _invoke(**overrides):
    """Call apply_config_changes with all form fields None except the overrides.

    apply now takes ``(request, *form_values, current_config)`` with form values
    in CONFIG_FORM_FIELDS order, so build that positional list (overrides applied
    by their build_config_from_form keyword).

    Numeric checks are guarded by ``is not None`` so unrelated fields are
    skipped. nanopore_dir/kraken_db are left empty, which appends 'required'
    errors -- harmless, since every error accumulates into the same list
    that is returned together. We assert on the specific bound message.
    """
    fn = _apply_callback()
    by_name = {kw: None for _, kw in CONFIG_FORM_FIELDS}
    by_name.update(overrides)
    values = [by_name[kw] for _, kw in CONFIG_FORM_FIELDS]
    # Apply is a configuration service operation from this tab's version
    # (plan 4b): the request, the form values, then the tab's
    # config-version, the draft and the form-refresh trigger.
    service = hold_config({"data_dir": "/tmp/nanometa_rangetest"})
    return fn({"n": 1}, *values, {"version": service.version}, None, False)


def _message(result) -> str:
    """Extract the toast message from the 4-tuple return."""
    toast = result[2]
    assert isinstance(toast, dict), toast
    assert toast.get("color") == "danger"
    return toast.get("message", "")


class TestRangeValidation:
    # Plan 4b, C8: each sentence names its field by its label
    # ("Alignment Confidence", "Minimum read length (bp)", "Skip
    # pre-existing files older than (minutes)").
    def test_mapq_above_max_rejected(self):
        assert "Alignment Confidence" in _message(_invoke(minimap2_min_mapq=99))

    def test_mapq_negative_rejected(self):
        assert "Alignment Confidence" in _message(_invoke(minimap2_min_mapq=-1))

    def test_validation_identity_above_100_rejected(self):
        assert "identity" in _message(_invoke(validation_identity=150)).lower()

    def test_kraken2_confidence_above_one_rejected(self):
        assert "confidence" in _message(_invoke(kraken2_confidence=2.0)).lower()

    def test_chopper_quality_above_max_rejected(self):
        assert "quality" in _message(_invoke(chopper_quality=99)).lower()

    def test_chopper_maxlength_below_minimum_rejected(self):
        assert "maximum read length" in _message(
            _invoke(chopper_minlength=1000, chopper_maxlength=500)).lower()

    def test_chopper_maxlength_empty_is_no_limit(self):
        assert "maximum read length" not in _message(
            _invoke(chopper_minlength=1000, chopper_maxlength=None)).lower()

    def test_chopper_minlength_negative_rejected(self):
        assert "minimum read length" in _message(_invoke(chopper_minlength=-5)).lower()

    def test_filtlong_minlength_negative_rejected(self):
        assert "minimum length" in _message(_invoke(filtlong_minlength=-5)).lower()

    # The "Alert Threshold" (danger_lower_limit) control was removed on
    # 2026-08-14: it had no consumer anywhere while its tooltip promised
    # detection-sensitivity control. Alerting uses each watchlist entry's own
    # alert_threshold. Its range test went with it.

    def test_blank_cores_field_is_the_pipeline_default(self):
        """The blank CPU Cores widget submits ""; the old ``cores < 1`` check
        raised TypeError and every Apply returned HTTP 500 (round-5 smoke
        test, 2026-09-03)."""
        result = _invoke(cores="")
        assert "CPU Cores" not in _message(result)

    def test_non_numeric_cores_rejected(self):
        assert "CPU Cores" in _message(_invoke(cores="four"))

    def test_max_file_age_negative_rejected(self):
        assert "skip pre-existing files older than" in _message(
            _invoke(max_file_age_minutes=-1)).lower()

    def test_min_reads_for_validation_below_one_rejected(self):
        assert "validation" in _message(_invoke(min_reads_for_validation=0)).lower()

    def test_in_range_values_produce_no_bound_error(self):
        # All within bounds: the only errors should be the required-field
        # ones (nanopore/kraken), never a bound message.
        msg = _message(_invoke(
            minimap2_min_mapq=30,
            validation_identity=90,
            kraken2_confidence=0.5,
            chopper_quality=10,
            chopper_minlength=1000,
            filtlong_minlength=1000,
        ))
        for needle in ("Alignment Confidence", "Validation identity threshold",
                       "Kraken2 confidence", "Minimum mean read quality",
                       "Minimum read length", "Filtlong minimum length"):
            assert needle not in msg
