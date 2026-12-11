"""GET /api/v1/alerts and GET /api/v1/alerts/{taxid}/samples.

The state hub holds the alert panel beside the verdict, built from the hits
the verdict decided on (``VerdictResult.dangerous``), and the two routes
serialise it. A card carries the first ``ALERT_CARD_SAMPLES_INLINE`` sample
rows and the full count; the per-sample route returns every row of one card.
"""

import os
import time
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.workflow.acknowledgements import EMPTY_LOG

pytestmark = pytest.mark.unit

#: No acknowledgement: what ``AlertPanelView.from_panel`` joins to the panel.
_NO_LOG = {"log": EMPTY_LOG,
           "now": datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)}

_REPORT = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t10\tR\t1\troot\n"
    " 50.00\t500\t500\tS\t263\t    Francisella tularensis\n"
    " 39.00\t390\t390\tS\t562\t    Escherichia coli\n"
)


class Backend:
    def __init__(self, status=None):
        self.status, self.config = status or {}, None

    def get_status(self):
        return dict(self.status)


def _client(main_dir=None, status=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend(status)
    boot = {"main_dir": str(main_dir), "blast_validation": True} if main_dir else None
    session = ConfigService(boot, backend=backend)
    return TestClient(create_api(backend, session, StateHub(backend, session)))


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache,
    )
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager,
    )

    def _clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()
        reset_watchlist_manager()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None,
    )
    _clear()
    yield
    _clear()


@pytest.fixture
def client(_isolated):
    """A client with no results directory configured."""
    return _client()


@pytest.fixture
def client_with_detection(_isolated, tmp_path):
    """Two barcodes carrying F. tularensis, watched at critical level."""
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager,
    )
    results = tmp_path / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True)
    back = time.time() - 120
    for sample in ("barcode01", "barcode02"):
        path = kraken / f"{sample}.kraken2.report.txt"
        path.write_text(_REPORT)
        os.utime(path, (back, back))
    os.utime(kraken, (back, back))
    manager = get_watchlist_manager()
    manager._entries.clear()
    manager._name_index.clear()
    manager.add_custom_entry({
        "taxid": 263, "name": "Francisella tularensis",
        "threat_level": "critical", "enabled": True,
        "alert_threshold": 10,
    })
    manager._loaded = True
    yield _client(results)


# --------------------------------------------------------------------------- #
# Constructed hits at scale, installed through the hub's seams. A real
# 96-barcode tree with 129 matching watchlist entries would cost seconds per
# test; the verdict and the per-sample attribution are replaced, and the
# panel build itself (gather_alert_panel, build_alert_panel) runs for real.
# --------------------------------------------------------------------------- #

_LEVELS = ("critical", "high", "moderate")


def _hits(n):
    return tuple(
        {
            "name": f"Burkholderia pseudomallei lineage {i:03d}",
            "common_name": f"Melioidosis agent, lineage {i:03d}",
            "taxid": 4_000_000 + i,
            "detected_taxid": 4_000_000 + i,
            "reads": 90_000 - i,
            "abundance": 12.3456,
            "threat_level": _LEVELS[i % 3],
            "action_required": ("Notify the biosafety officer and hold the "
                                "samples for confirmatory testing"),
            "ambiguous_with": ["Burkholderia mallei"] if i % 7 == 0 else [],
        }
        for i in range(n)
    )


def _rows(n_samples, taxid):
    rows = [
        {"sample": f"barcode{j:02d}", "reads": 1000 + (taxid * 7 + j * 13) % 997,
         "abundance": 0.123456, "is_negative_control": j == n_samples}
        for j in range(1, n_samples + 1)
    ]
    rows.sort(key=lambda r: r["reads"], reverse=True)
    return rows


@pytest.fixture
def scaled_client(_isolated, tmp_path):
    from nanometa_live.api import hub as hub_mod
    from nanometa_live.app.tabs.verdict_states import VerdictDescriptor
    from nanometa_live.viewmodels import alerts
    from nanometa_live.viewmodels.verdict import VerdictResult

    results = tmp_path / "results"
    (results / "kraken2").mkdir(parents=True)

    def make(n_hits, n_samples, validation_lookup=None):
        hits = _hits(n_hits)
        result = VerdictResult(
            descriptor=VerdictDescriptor(
                state="ACTION_REQUIRED", icon="", icon_color="",
                title="ACTION REQUIRED", subtitle="", sub_color="",
                bg_color="", border_color=""),
            main_dir=str(results), dangerous=hits)
        attribution = {h["taxid"]: _rows(n_samples, h["taxid"]) for h in hits}
        patches = [
            patch.object(hub_mod, "server_verdict",
                         lambda *a, **kw: result),
            patch.object(alerts, "_attribution_for_hits",
                         lambda *a, **kw: attribution),
        ]
        if validation_lookup is not None:
            from nanometa_live.app.tabs import dashboard_helpers
            patches.append(patch.object(
                dashboard_helpers, "_load_validation_lookup",
                lambda *a, **kw: validation_lookup))
        for p in patches:
            p.start()
        return _client(results), hits, attribution, patches

    started = []

    def factory(n_hits, n_samples, validation_lookup=None):
        client, hits, attribution, patches = make(n_hits, n_samples,
                                                  validation_lookup)
        started.extend(patches)
        return client, hits, attribution

    yield factory
    for p in started:
        p.stop()


@pytest.fixture
def client_96_barcodes(scaled_client):
    return scaled_client(1, 96)


#: Validation ran for a taxid none of the hits carries, so every card
#: carries the "pending" summary: the longest badge detail the panel sends
#: (182 characters at 96 samples).
_VALIDATION_ELSEWHERE = {
    ("barcode01", 1): {"status": "validated", "identity": 97.0,
                       "method": "blast", "validated_reads": 10,
                       "total_reads": 12},
}


@pytest.fixture
def client_129_hits_96_barcodes(scaled_client):
    return scaled_client(129, 96, _VALIDATION_ELSEWHERE)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

def test_alerts_lists_the_detection_the_verdict_reports(client_with_detection):
    client = client_with_detection
    v = client.get("/api/v1/verdict").json()
    a = client.get("/api/v1/alerts").json()
    assert v["verdict"]["state"] == "ACTION_REQUIRED" and a["epoch"] == v["epoch"]
    assert [c["name"] for c in a["panel"]["cards"]] == ["Francisella tularensis"]
    assert a["results_dir"] == v["results_dir"]
    card = a["panel"]["cards"][0]
    assert card["tier"] == "critical"
    assert card["sample_count"] == 2
    assert sorted(s["sample"] for s in card["samples"]) == [
        "barcode01", "barcode02"]
    assert a["panel"]["total"] == a["panel"]["critical_count"] == 1


def test_alerts_is_empty_not_an_error_without_results(client):
    response = client.get("/api/v1/alerts")
    assert response.status_code == 200
    panel = response.json()["panel"]
    assert panel["total"] == 0 and panel["cards"] == []
    assert panel["error"] is None


def test_card_carries_five_samples_and_the_full_count(client_96_barcodes):
    from nanometa_live.api.models import ALERT_CARD_SAMPLES_INLINE
    client, hits, attribution = client_96_barcodes
    card = client.get("/api/v1/alerts").json()["panel"]["cards"][0]
    assert ALERT_CARD_SAMPLES_INLINE == 5
    assert len(card["samples"]) == 5 and card["sample_count"] == 96
    expected = attribution[hits[0]["taxid"]][:5]
    assert [s["sample"] for s in card["samples"]] == [
        r["sample"] for r in expected]


def test_sample_list_endpoint_returns_every_sample(client_96_barcodes):
    client, hits, attribution = client_96_barcodes
    taxid = client.get("/api/v1/alerts").json()["panel"]["cards"][0][
        "attribution_taxid"]
    assert taxid == hits[0]["taxid"]
    body = client.get(f"/api/v1/alerts/{taxid}/samples").json()
    assert body["taxid"] == taxid
    assert len(body["samples"]) == 96
    reads = [s["reads"] for s in body["samples"]]
    assert reads == sorted(reads, reverse=True)
    assert [s["sample"] for s in body["samples"]] == [
        r["sample"] for r in attribution[taxid]]
    assert sum(s["is_negative_control"] for s in body["samples"]) == 1


def _not_found(response, taxid):
    # The route's own 404, not the router's for an unknown path.
    return (response.status_code == 404
            and response.json()["detail"] == f"No alert card for taxid {taxid}")


def test_sample_list_is_404_for_an_unknown_taxid(client):
    assert _not_found(client.get("/api/v1/alerts/263/samples"), 263)


def test_sample_list_is_404_for_a_hidden_card(client_129_hits_96_barcodes):
    # Only a shown card can be opened; a hit the display cap hid has no
    # card to open from.
    client, hits, _ = client_129_hits_96_barcodes
    hidden = hits[-1]["taxid"]
    assert _not_found(client.get(f"/api/v1/alerts/{hidden}/samples"), hidden)


def test_alerts_payload_budget(client_129_hits_96_barcodes):
    client, _, _ = client_129_hits_96_barcodes
    response = client.get("/api/v1/alerts")
    panel = response.json()["panel"]
    assert panel["total"] == 129 and len(panel["cards"]) == 30
    assert panel["overflow_count"] == 99
    assert all(c["sample_count"] == 96 for c in panel["cards"])
    # The validation words are inside the measured size.
    assert all(c["validation"] is not None
               and c["validation"]["label"] == "Pending"
               and c["validation"]["detail"].endswith(
                   "Click Validate on the Organisms tab to add it. . 0 of 96 "
                   "samples have validation results")
               for c in panel["cards"])
    assert len(response.content) <= 64_000, len(response.content)


def test_panel_error_is_data_not_a_500(client_with_detection, monkeypatch):
    from nanometa_live.api import hub as hub_mod

    def broken(*_a, **_kw):
        raise RuntimeError("attribution store gone")

    monkeypatch.setattr(hub_mod, "gather_alert_panel", broken)
    response = client_with_detection.get("/api/v1/alerts")
    assert response.status_code == 200
    panel = response.json()["panel"]
    assert "attribution store gone" in panel["error"]
    assert panel["cards"] == []
    # The verdict is not affected by a panel failure.
    verdict = client_with_detection.get("/api/v1/verdict").json()
    assert verdict["verdict"]["state"] == "ACTION_REQUIRED"


def test_a_failed_verdict_gives_an_empty_panel_with_its_message(
        client_with_detection, monkeypatch):
    from nanometa_live.api import hub as hub_mod

    def broken(*_a, **_kw):
        raise ValueError("invalid literal for int()")

    monkeypatch.setattr(hub_mod, "server_verdict", broken)
    alerts = client_with_detection.get("/api/v1/alerts").json()
    verdict = client_with_detection.get("/api/v1/verdict").json()
    assert verdict["verdict"]["state"] == "RESULTS_UNREADABLE"
    assert alerts["panel"]["cards"] == []
    assert alerts["panel"]["error"] == verdict["verdict"]["subtitle"]


def test_a_returned_unreadable_verdict_gives_a_panel_with_its_message(
        client_with_detection, monkeypatch):
    # The usual way a loader failure arrives: gather_verdict returns
    # RESULTS UNREADABLE (no hits) instead of raising.
    from nanometa_live.viewmodels import verdict as verdict_mod

    def broken(*_a, **_kw):
        raise ValueError("truncated report")

    monkeypatch.setattr(verdict_mod, "load_kraken_data", broken)
    alerts = client_with_detection.get("/api/v1/alerts")
    verdict = client_with_detection.get("/api/v1/verdict").json()
    assert alerts.status_code == 200
    panel = alerts.json()["panel"]
    assert verdict["verdict"]["state"] == "RESULTS_UNREADABLE"
    assert panel["cards"] == [] and panel["total"] == 0
    assert panel["error"] == verdict["verdict"]["subtitle"]


# --------------------------------------------------------------------------- #
# The validation badge's words travel with the card
# --------------------------------------------------------------------------- #

def _card_with(validation):
    from nanometa_live.viewmodels.alerts import AlertCard
    return AlertCard(
        tier="critical", name="Francisella tularensis", common_name="",
        taxid=263, reads=500, abundance_pct=50.0, confidence="HIGH",
        recommendation="Contact your safety officer immediately",
        samples=(), attribution_taxid=None, validation=validation,
        ambiguous_with=())


@pytest.mark.parametrize("tier", ["critical", "high", "watched"])
def test_a_card_carries_the_badge_words_the_dash_card_shows(tier):
    from dataclasses import replace

    from nanometa_live.api.models import AlertPanelView
    from nanometa_live.app.components.pathogen_alert import _validation_badge
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    summary = {"status": "confirmed", "identity": 97.2, "method": "blast",
               "n_validated": 2, "n_samples": 3, "n_best": 2}
    card = replace(_card_with(summary), tier=tier)
    view = AlertPanelView.from_panel(
        replace(EMPTY_ALERT_PANEL, cards=(card,), critical_count=1), **_NO_LOG)
    validation = view.cards[0].validation
    # Every tier's Dash card calls _validation_badge with show_identity left
    # at its default, so each tier shows the same words.
    badge = _validation_badge(summary)
    assert validation.label == badge.children[1]
    assert validation.label == "Validated · 97% identity (in 2 of 3 samples)"
    assert validation.detail == badge.title
    assert validation.status == "confirmed" and validation.n_best == 2


def test_a_summary_without_a_badge_is_sent_as_no_validation():
    from dataclasses import replace

    from nanometa_live.api.models import AlertPanelView
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    cards = (_card_with({"status": "no_data", "identity": 0.0, "method": "",
                         "n_validated": 0, "n_samples": 1}),
             _card_with(None))
    view = AlertPanelView.from_panel(
        replace(EMPTY_ALERT_PANEL, cards=cards, critical_count=2), **_NO_LOG)
    assert [c.validation for c in view.cards] == [None, None]


# --------------------------------------------------------------------------- #
# Read support and sample names, worded in Python
# --------------------------------------------------------------------------- #

def _view_of(card):
    from dataclasses import replace

    from nanometa_live.api.models import AlertPanelView
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    return AlertPanelView.from_panel(replace(
        EMPTY_ALERT_PANEL, cards=(card,), critical_count=1),
        **_NO_LOG).cards[0]


@pytest.mark.parametrize("confidence,label", [
    ("HIGH", "High read support"), ("MODERATE", "Moderate read support"),
    ("LOW", "Low read support")])
def test_a_card_carries_the_read_support_words_of_the_dash_card(confidence,
                                                                label):
    from dataclasses import replace

    from nanometa_live.core.utils.read_support import READ_SUPPORT_TOOLTIP
    view = _view_of(replace(_card_with(None), confidence=confidence))
    assert view.confidence_label == label
    assert view.confidence_detail == READ_SUPPORT_TOOLTIP
    assert "100 or more classified reads is high" in view.confidence_detail


def test_no_read_support_words_without_a_confidence():
    from dataclasses import replace
    view = _view_of(replace(_card_with(None), tier="watched", confidence=None))
    assert view.confidence_label is None and view.confidence_detail is None


def test_sample_rows_carry_the_display_name():
    from dataclasses import replace

    from nanometa_live.api.models import AlertSampleView
    from nanometa_live.viewmodels.alerts import AlertSample
    rows = (AlertSample("unclassified", 9, 0.1, False),
            AlertSample("barcode01", 5, 0.1, False))
    view = _view_of(replace(_card_with(None), samples=rows))
    assert [(s.sample, s.display_name) for s in view.samples] == [
        ("unclassified", "unclassified (no barcode)"),
        ("barcode01", "barcode01")]
    one = AlertSampleView.from_sample(rows[0])
    assert one.display_name == "unclassified (no barcode)"
