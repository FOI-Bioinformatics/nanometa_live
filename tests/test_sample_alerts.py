"""The watched organisms stated per sample (operator review of /v2, 2026-12-24)."""
import dataclasses

import pytest

from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL, SampleAlert, _hits_by_sample, build_alert_panel)
from nanometa_live.viewmodels.sample_alerts import (
    BELOW, NONE, NOT_COUNTED_DETAIL, NOT_KNOWN, NOT_SCREENED_DETAIL,
    SAMPLES_UNREAD_DETAIL, TOO_FEW, alert_count_and_tone, sample_alerts_cell)

pytestmark = pytest.mark.unit

FT = {"name": "Francisella tularensis", "threat_level": "critical",
      "taxid": 263, "detected_taxid": 263, "threshold": 10, "reads": 4435}
EC = {"name": "Escherichia coli", "threat_level": "moderate",
      "taxid": 562, "detected_taxid": 562, "threshold": 10, "reads": 9000}


def _row(sample, reads):
    return {"sample": sample, "reads": reads, "abundance": 1.0,
            "is_negative_control": False}


ROWS = {263: [_row("barcode36", 4429), _row("barcode16", 6)],
        562: [_row("barcode36", 9000)]}


def _panel(**kw):
    return dataclasses.replace(
        EMPTY_ALERT_PANEL, by_sample=_hits_by_sample([FT, EC], ROWS), **kw)


def _cell(sample, panel=None, state="ACTION_REQUIRED", reads=50_000,
          unreadable=0):
    return sample_alerts_cell(
        sample, panel=panel or _panel(), verdict_state=state, reads=reads,
        unreadable_reports=unreadable, low_read_floor=10)


def test_a_sample_names_what_it_carries():
    cell = _cell("barcode36")
    assert cell.count == 2 and cell.tone == "danger"
    assert cell.text == "Escherichia coli (9,000 reads) +1 more"
    assert "Francisella tularensis (4,429 reads)" in cell.detail


def test_reads_below_the_threshold_are_stated_as_that_and_count_as_no_alert():
    cell = _cell("barcode16")
    assert (cell.count, cell.tone) == (0, "neutral")
    assert cell.text == BELOW + "Francisella tularensis (6 reads)"


def test_only_moderate_alerts_are_a_caution():
    assert alert_count_and_tone(
        [SampleAlert("E", "watched", 50, True),
         SampleAlert("F", "critical", 2, False)]) == (1, "caution")


@pytest.mark.parametrize("kwargs, text, detail", [
    ({}, NONE, None),
    ({"reads": 9}, TOO_FEW, None),
    ({"reads": None}, NOT_KNOWN, NOT_COUNTED_DETAIL),
    ({"unreadable": 1}, NOT_KNOWN, NOT_COUNTED_DETAIL),
    ({"state": "NOT_SCREENED"}, NOT_KNOWN, NOT_SCREENED_DETAIL),
    ({"state": "PIPELINE_ERROR"}, NOT_KNOWN, NOT_SCREENED_DETAIL),
    ({"panel": dataclasses.replace(EMPTY_ALERT_PANEL, error="x")},
     NOT_KNOWN, SAMPLES_UNREAD_DETAIL),
])
def test_none_is_said_only_of_a_counted_and_screened_sample(kwargs, text, detail):
    cell = _cell("barcode01", **kwargs)
    assert (cell.text, cell.detail) == (text, detail)
    assert (cell.count is None) == (text == NOT_KNOWN)


def test_an_alert_the_card_cap_hides_is_still_stated_for_its_sample(tmp_path):
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    hits = [{**FT, "name": f"Organism {i}", "taxid": 9000 + i,
             "detected_taxid": 9000 + i}
            for i in range(ALERT_PANEL_CARD_CAP + 1)]
    last = 9000 + ALERT_PANEL_CARD_CAP
    panel = build_alert_panel(hits, {last: [_row("barcode77", 50)]},
                              str(tmp_path), {})
    assert all(c.name != hits[-1]["name"] for c in panel.cards)
    assert panel.by_sample == {"barcode77": (
        SampleAlert(hits[-1]["name"], "critical", 50, True),)}
