"""The Dash alert panel is rendered from the view model.

Every card name, read count, the overflow row and the summary heading the
Dash panel shows must come from ``AlertPanel``, which the API serialises, so
the two surfaces cannot state different things about one run.
"""

from unittest.mock import patch

import pytest

from nanometa_live.app.tabs import dashboard_helpers
from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
from nanometa_live.core.workflow.acknowledgements import EMPTY_LOG
from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL, build_alert_panel
from tests.test_reports_helpers import _all_text, _walk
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
    text = _all_text(render_alert_panel(panel, EMPTY_LOG)[0])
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
    text = _all_text(render_alert_panel(panel, EMPTY_LOG)[0])
    assert f"Watched Species ({panel.watched_count})" in text


def test_the_empty_panel_is_hidden():
    _component, style = render_alert_panel(EMPTY_ALERT_PANEL, EMPTY_LOG)
    assert style == {"display": "none"}


@pytest.mark.parametrize("reads,label", [(12, "low read support"),
                                         (50, "moderate read support"),
                                         (500, "high read support")])
def test_a_high_risk_card_states_the_read_support_of_its_reads(reads, label):
    hit = {"name": "Testus highus", "common_name": "", "taxid": 1,
           "detected_taxid": 1, "reads": reads, "abundance": 0.5,
           "threat_level": "high", "ambiguous_with": []}
    text = _all_text(render_alert_panel(
        build_alert_panel([hit], {}, None), EMPTY_LOG)[0])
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
    assert str(render_alert_panel(with_summary, EMPTY_LOG)[0]) == str(
        render_alert_panel(without, EMPTY_LOG)[0])


# --------------------------------------------------------------------------- #
# Each card shows its own values
# --------------------------------------------------------------------------- #

def _hit(taxid, name, common, reads, level, action=None):
    hit = {"name": name, "common_name": common, "taxid": taxid,
           "detected_taxid": taxid, "reads": reads,
           "abundance": reads / 100, "threat_level": level,
           "ambiguous_with": []}
    if action is not None:
        hit["action_required"] = action
    return hit


#: Six hits whose every shown value differs from card to card: two per tier,
#: read counts in each read-support band, their own recommendation, samples
#: and validation outcome.
_DISTINCT_HITS = [
    _hit(11, "Alpha critica", "alpha fever", 500, "critical",
         "Isolate the alpha samples"),
    _hit(12, "Beta critica", "beta fever", 12, "critical",
         "Call the beta desk"),
    _hit(21, "Gamma alta", "gamma pox", 50, "high",
         "Hold gamma for testing"),
    _hit(22, "Delta alta", "delta pox", 900, "high",
         "Notify the delta officer"),
    _hit(31, "Epsilon visa", "", 77, "moderate"),
    _hit(32, "Zeta visa", "", 33, "moderate"),
]

_DISTINCT_SAMPLES = {
    h["taxid"]: [
        {"sample": f"bc{h['taxid']}a", "reads": h["reads"] - 2,
         "abundance": 0.1, "is_negative_control": False},
        {"sample": f"bc{h['taxid']}b", "reads": 2, "abundance": 0.01,
         "is_negative_control": True},
    ]
    for h in _DISTINCT_HITS
}

_DISTINCT_VALIDATION = {
    ("bc11a", 11): {"status": "validated", "identity": 97.0,
                    "method": "blast", "validated_reads": 10,
                    "total_reads": 12},
    ("bc21a", 21): {"status": "low", "identity": 80.0, "method": "minimap2",
                    "validated_reads": 1, "total_reads": 12},
    ("bc31a", 31): {"status": "partial", "identity": 92.0, "method": "blast",
                    "validated_reads": 1, "total_reads": 12},
}

_PENDING = ("Validation has run for other detections in this run, but this "
            "one has not been confirmed yet. Click Validate on the Organisms "
            "tab to add it. . 0 of 2 samples have validation results")

#: taxid -> what that card, and no other, shows: name, read count, read
#: support, recommendation, sample chips, the first chip's detail, and the
#: validation badge's label and detail. The Dash high-risk card shows no
#: recommendation (``HighRiskPathogenAlert`` computes it and does not render
#: it), and the watched card has none.
_EXPECTED_CARDS = {
    11: ("Alpha critica", "500 DNA matches", "High read support",
         "Isolate the alpha samples", "bc11a bc11b (NC)",
         "498 reads | 0.10% of sample | #1 by read count",
         "Validated \u00b7 97% identity (in 1 of 2 samples)",
         "Sequences confirmed by reference-genome comparison . 1 of 2 "
         "samples have validation results . Method: blast"),
    12: ("Beta critica", "12 DNA matches", "Low read support",
         "Call the beta desk", "bc12a bc12b (NC)",
         "10 reads | 0.10% of sample | #1 by read count",
         "Pending", _PENDING),
    21: ("Gamma alta", "50 DNA matches", "moderate read support",
         None, "bc21a bc21b (NC)",
         "48 reads | 0.10% of sample | #1 by read count",
         "Not validated (in 1 of 2 samples)",
         "Below validation threshold; treat with caution . 1 of 2 samples "
         "have validation results . Method: minimap2"),
    22: ("Delta alta", "900 DNA matches", "high read support",
         None, "bc22a bc22b (NC)",
         "898 reads | 0.10% of sample | #1 by read count",
         "Pending", _PENDING),
    31: ("Epsilon visa", "77 matches", None, None, "bc31a +1 more",
         "75 reads | 0.10% of sample | #1 by read count",
         "Partial \u00b7 92% identity (in 1 of 2 samples)",
         "Some samples confirmed; review per-sample detail . 1 of 2 "
         "samples have validation results . Method: blast"),
    32: ("Zeta visa", "33 matches", None, None, "bc32a +1 more",
         "31 reads | 0.10% of sample | #1 by read count",
         "Pending", _PENDING),
}


def _card_components(content):
    """taxid -> the component of that card in the rendered panel."""
    found = {}
    for child in content.children:
        for node in _walk(child):
            ident = getattr(node, "id", None)
            if (isinstance(ident, dict)
                    and ident.get("type") == "pathogen-view-report"):
                found[ident["taxid"]] = child
                break
    return found


def _titles(component):
    return [getattr(n, "title", None) for n in _walk(component)
            if getattr(n, "title", None)]


def test_each_card_shows_its_own_values():
    with patch.object(dashboard_helpers, "_load_validation_lookup",
                      lambda main_dir: _DISTINCT_VALIDATION):
        panel = build_alert_panel(_DISTINCT_HITS, _DISTINCT_SAMPLES, "/x",
                                  {"blast_validation": True})
    content, _style = render_alert_panel(panel, EMPTY_LOG)
    cards = _card_components(content)
    assert sorted(cards) == sorted(_EXPECTED_CARDS)
    names = {v[0] for v in _EXPECTED_CARDS.values()}
    for taxid, (name, reads, support, action, chips, chip_detail,
                badge, badge_detail) in _EXPECTED_CARDS.items():
        text = _all_text(cards[taxid])
        titles = _titles(cards[taxid])
        assert name in text, (taxid, text)
        assert not [n for n in names - {name} if n in text], (taxid, text)
        assert reads in text, (taxid, text)
        assert badge in text and badge_detail in titles, (taxid, text)
        assert chips in text and chip_detail in titles, (taxid, text)
        if support is not None:
            assert support in text, (taxid, text)
        if action is not None:
            assert action in text, (taxid, text)
        else:
            assert "Recommended Action" not in text, (taxid, text)


# --------------------------------------------------------------------------- #
# The Dash callback and the state hub hold the same panel
# --------------------------------------------------------------------------- #

_PARITY_ENTRIES = [
    {"taxid": 263, "name": "Francisella tularensis",
     "threat_level": "critical", "alert_threshold": 10},
    {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
     "alert_threshold": 10},
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "high",
     "alert_threshold": 5},
    {"taxid": 1773, "name": "Mycobacterium tuberculosis",
     "threat_level": "critical", "alert_threshold": 8},
    {"taxid": 562, "name": "Escherichia coli", "threat_level": "moderate",
     "alert_threshold": 10},
] + [
    {"taxid": 900000 + i, "name": f"Testus species{i:02d}",
     "threat_level": "moderate", "alert_threshold": 5}
    for i in range(31)
]

#: Reads per sample. barcode04 is the declared negative control and carries
#: 6 reads of F. tularensis. M. tuberculosis is spread thin (3/4/3): no
#: sample reaches the per-sample discovery floor, so its card's samples come
#: from the second look. 36 hits above threshold, so the 30-card cap hides 6.
_PARITY_READS = {
    "barcode01": {263: 900, 1392: 40, 632: 7, 1773: 3, 562: 300},
    "barcode02": {263: 60, 1392: 600, 632: 5, 1773: 4, 562: 20},
    "barcode03": {263: 0, 1392: 0, 632: 0, 1773: 3, 562: 50},
    "barcode04": {263: 6, 1392: 0, 632: 0, 1773: 0, 562: 0},
}
for _sample, _counts in _PARITY_READS.items():
    for _i in range(31):
        _counts[900000 + _i] = 10 + _i if _sample != "barcode04" else 0


def _blast(taxid, species, reads, hits, identity, status):
    return {"taxid": taxid, "species": species, "validation_method": "blast",
            "kraken_reads": reads, "extracted_reads": reads,
            "blast_hits": hits, "hit_rate": round(hits / reads, 2),
            "avg_identity": identity, "avg_coverage": 50.0,
            "validation_status": status}


def _write_parity_tree(root):
    import json
    import os
    import time
    names = {e["taxid"]: e["name"] for e in _PARITY_ENTRIES}
    kraken = root / "kraken2"
    kraken.mkdir(parents=True)
    settled = time.time() - 300
    for sample, counts in _PARITY_READS.items():
        total = sum(counts.values()) + 1000
        lines = [f"{100 * 1000 / total:6.2f}\t1000\t1000\tU\t0\tunclassified",
                 f"{100 * (total - 1000) / total:6.2f}\t{total - 1000}\t0\t"
                 f"R\t1\troot"]
        lines += [f"{100 * n / total:6.2f}\t{n}\t{n}\tS\t{t}\t    {names[t]}"
                  for t, n in counts.items() if n]
        report = kraken / f"{sample}.kraken2.report.txt"
        report.write_text("\n".join(lines) + "\n")
        os.utime(report, (settled, settled))
    validation = root / "validation"
    validation.mkdir()
    results = {
        "barcode01": {"263": _blast(263, "Francisella tularensis", 900, 850,
                                    97.5, "confirmed")},
        "barcode02": {
            "263": _blast(263, "Francisella tularensis", 60, 20, 91.0,
                          "uncertain"),
            "1392": _blast(1392, "Bacillus anthracis", 600, 580, 98.0,
                           "confirmed")},
    }
    aggregate = validation / "validation_results.json"
    aggregate.write_text(json.dumps({
        "pipeline_version": "1.1.0", "validation_method": "blast",
        "timestamp": "2026-11-27T12:00:00+00:00",
        "thresholds": {"hit_rate": 0.5, "identity": 90.0},
        "results": results}))
    os.utime(aggregate, (settled, settled))
    for directory in (kraken, validation, root):
        os.utime(directory, (settled, settled))


@pytest.fixture
def parity_tree(monkeypatch, tmp_path):
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager, reset_watchlist_manager)

    def clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()
        reset_watchlist_manager()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    clear()
    manager = get_watchlist_manager()
    manager._entries.clear()
    manager._name_index.clear()
    for entry in _PARITY_ENTRIES:
        manager.add_custom_entry(dict(entry, enabled=True))
    manager._loaded = True
    tree = tmp_path / "results"
    _write_parity_tree(tree)
    yield tree
    clear()


def test_the_dash_callback_and_the_hub_hold_the_same_panel(parity_tree):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.app.tabs import dashboard_tab
    from nanometa_live.core.utils.sample_detector import (
        get_available_samples)
    from tests.dash_test_utils import get_callback_fn, make_callback_app

    config = {"results_output_directory": str(parity_tree),
              "visualization_only": True,
              "negative_control_samples": ["barcode04"],
              "min_reads_for_validation": 10}
    status = {"running": False, "completed": True}

    # The Dash path: the callback, with the panel it renders captured.
    rendered = []

    def capture(panel, log):
        rendered.append(panel)
        return render_alert_panel(panel, log)

    app = make_callback_app(dashboard_tab.register_dashboard_callbacks)
    fn = get_callback_fn(app, "dashboard-pathogen-alert-container",
                         input_contains="watchlist-tab-state")
    with patch.object(dashboard_tab, "interval_tick_is_redundant",
                      lambda *a, **k: False), \
            patch.object(dashboard_tab, "interval_tick_debounced",
                         lambda *a, **k: False), \
            patch.object(dashboard_tab, "render_alert_panel", capture):
        dash_component, dash_style, _line, _dir = fn(
            {"fp": 1}, {}, 1, None, config, status,
            get_available_samples(str(parity_tree)))

    # The hub path.
    class Backend:
        config = None

        def get_status(self):
            return dict(status)

    backend = Backend()
    session = ConfigService(config, backend=backend)
    snap = StateHub(backend, session).snapshot()

    assert snap.verdict.state == "ACTION_REQUIRED"
    assert snap.alerts.error is None
    [dash_panel] = rendered
    hub_panel = snap.alerts

    # What the tree was built to exercise is there.
    assert (hub_panel.total, len(hub_panel.cards),
            hub_panel.overflow_count) == (36, 30, 6)
    by_name = {c.name: c for c in hub_panel.cards}
    assert [(r.sample, r.reads, r.is_negative_control)
            for r in by_name["Francisella tularensis"].samples] == [
        ("barcode01", 900, False), ("barcode02", 60, False),
        ("barcode04", 6, True)]
    assert [(r.sample, r.reads) for r in
            by_name["Mycobacterium tuberculosis"].samples] == [
        ("barcode02", 4), ("barcode01", 3), ("barcode03", 3)]
    # Confirmed in one sample and uncertain in another, confirmed, and
    # pending (validation ran for other taxids only).
    assert {k: by_name["Francisella tularensis"].validation[k]
            for k in ("status", "n_validated", "n_samples", "n_best")} == {
        "status": "confirmed", "n_validated": 2, "n_samples": 3,
        "n_best": 1}
    assert by_name["Bacillus anthracis"].validation["status"] == "confirmed"
    assert by_name["Yersinia pestis"].validation["status"] == "pending"

    # Card for card and sample row for sample row.
    assert len(dash_panel.cards) == len(hub_panel.cards)
    for dash_card, hub_card in zip(dash_panel.cards, hub_panel.cards):
        assert dash_card == hub_card, dash_card.name
        assert dash_card.samples == hub_card.samples, dash_card.name
    assert dash_panel == hub_panel

    # And the rendered panel, byte for byte (one process, so the badge ids
    # that hash their tooltip agree).
    hub_component, hub_style = render_alert_panel(hub_panel, EMPTY_LOG)
    assert dash_style == hub_style == {"display": "block"}
    assert str(dash_component) == str(hub_component)
