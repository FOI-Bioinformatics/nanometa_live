"""The Dash alert panel is rendered from the view model.

Every card name, read count, the overflow row and the summary heading the
Dash panel shows must come from ``AlertPanel``, which the API serialises, so
the two surfaces cannot state different things about one run.
"""

from unittest.mock import patch

import pytest

from nanometa_live.app.tabs.dashboard_helpers import (
    _create_pathogen_alert_panel,
    render_alert_panel,
)
from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL, build_alert_panel
from tests.test_reports_helpers import _all_text
from tests.test_viewmodels_alerts import _hits

pytestmark = pytest.mark.unit


def _samples_for(hits):
    return {
        h["taxid"]: [
            {"sample": "barcode01", "reads": 900, "abundance": 0.75,
             "is_negative_control": False},
            {"sample": "barcode16", "reads": 6, "abundance": 0.02,
             "is_negative_control": True},
        ]
        for h in hits
    }


@pytest.mark.parametrize("hits", [1, 3, 31, 129])
def test_dash_panel_text_comes_from_the_view_model(hits):
    panel = build_alert_panel(_hits(hits), _samples_for(_hits(hits)), None)
    text = _all_text(render_alert_panel(panel)[0])
    for card in panel.cards:
        assert card.name in text and f"{card.reads:,}" in text
    if panel.overflow_count:
        assert (f"...and {panel.overflow_count} more watched organisms "
                f"above threshold") in text
    assert (f"{panel.total} WATCHED ORGANISMS DETECTED" in text) == (
        panel.total > 1)


@pytest.mark.parametrize("hits", [3, 31, 129])
def test_watched_group_counts_every_watched_hit(hits):
    panel = build_alert_panel(_hits(hits), {}, None)
    text = _all_text(render_alert_panel(panel)[0])
    assert f"Watched Species ({panel.watched_count})" in text


def test_the_empty_panel_is_hidden():
    _component, style = render_alert_panel(EMPTY_ALERT_PANEL)
    assert style == {"display": "none"}


@pytest.mark.parametrize("hits", [1, 3, 31, 129])
def test_legacy_entry_point_is_a_thin_wrapper(hits):
    detections = _hits(hits)
    samples = _samples_for(detections)
    with patch(
        "nanometa_live.app.tabs.dashboard_helpers."
        "_check_pathogens_with_mapping",
        return_value=detections,
    ):
        legacy, legacy_style = _create_pathogen_alert_panel(
            detections, [], {}, samples, main_dir=None)
    direct, direct_style = render_alert_panel(
        build_alert_panel(detections, samples, None))
    assert _all_text(legacy) == _all_text(direct)
    assert str(legacy) == str(direct)
    assert legacy_style == direct_style == {"display": "block"}


@pytest.mark.parametrize("reads,label", [(12, "low read support"),
                                         (50, "moderate read support"),
                                         (500, "high read support")])
def test_a_high_risk_card_states_the_read_support_of_its_reads(reads, label):
    hit = {"name": "Testus highus", "common_name": "", "taxid": 1,
           "detected_taxid": 1, "reads": reads, "abundance": 0.5,
           "threat_level": "high", "ambiguous_with": []}
    text = _all_text(render_alert_panel(build_alert_panel([hit], {}, None))[0])
    assert label in text
    for other in ("low read support", "moderate read support",
                  "high read support"):
        if other != label:
            assert other not in text


@pytest.mark.parametrize("tier", ["critical", "high", "moderate"])
def test_a_no_data_validation_summary_renders_as_no_validation(tier):
    # The API sends validation null for a summary whose status has no badge
    # (no_data); the Dash card, which reads AlertCard.validation, must render
    # exactly as it does with no validation at all.
    from dataclasses import replace
    hit = {"name": "Testus", "common_name": "", "taxid": 1,
           "detected_taxid": 1, "reads": 500, "abundance": 0.5,
           "threat_level": tier, "ambiguous_with": []}
    panel = build_alert_panel([hit], {}, None)
    no_data = {"status": "no_data", "identity": 0.0, "method": "",
               "n_validated": 0, "n_samples": 1}
    with_summary = replace(panel, cards=(replace(panel.cards[0],
                                                 validation=no_data),))
    without = replace(panel, cards=(replace(panel.cards[0], validation=None),))
    assert str(render_alert_panel(with_summary)[0]) == str(
        render_alert_panel(without)[0])
