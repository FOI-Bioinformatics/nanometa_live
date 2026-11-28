"""The alert panel as a view model (``viewmodels/alerts.py``).

The Dash alert panel and the HTTP API render one ``AlertPanel``. These tests
pin what the panel holds: the display cap that hides cards but never state,
the tier of each hit, the one-card-per-attribution-key rule, the validation
summary including "pending", and that ``gather_alert_panel`` works from the
hits the verdict already decided on without loading the aggregate again.
"""

import importlib
import json
import os
import sys
import time
from unittest.mock import patch

import pytest

from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL,
    AlertPanel,
    build_alert_panel,
    gather_alert_panel,
)

pytestmark = pytest.mark.unit

_TIERS = ("critical", "high", "moderate")


def _hits(n, tier=None):
    """``n`` threat-sorted hits; with no tier they cycle through all three."""
    return [
        {
            "name": f"Organism {i:03d}",
            "common_name": f"common {i}",
            "taxid": 100000 + i,
            "detected_taxid": 100000 + i,
            "reads": 5000 - i,
            "abundance": 1.25,
            "threat_level": tier or _TIERS[i % 3],
            "action_required": "Notify the safety officer",
            "ambiguous_with": [],
        }
        for i in range(n)
    ]


def _sample(name, reads, abundance=0.5, is_nc=False):
    return {"sample": name, "reads": reads, "abundance": abundance,
            "is_negative_control": is_nc}


# --------------------------------------------------------------------------- #
# build_alert_panel
# --------------------------------------------------------------------------- #

def test_cap_hides_cards_never_state():
    panel = build_alert_panel(_hits(129, tier="critical"), {}, None)
    assert len(panel.cards) == 30 and panel.overflow_count == 99
    assert panel.critical_count == 129 and panel.total == 129
    assert panel.overflow_names == tuple(h["name"] for h in _hits(129)[30:33])


def test_cards_keep_the_threat_order_they_arrived_in():
    hits = _hits(5)
    hits.reverse()
    panel = build_alert_panel(hits, {}, None)
    assert [c.name for c in panel.cards] == [h["name"] for h in hits]


def test_tiers_follow_threat_level():
    hits = _hits(5)
    for hit, level in zip(hits, ["critical", "high", "high_risk",
                                 "moderate", "low"]):
        hit["threat_level"] = level
    panel = build_alert_panel(hits, {}, None)
    assert [c.tier for c in panel.cards] == [
        "critical", "high", "high", "watched", "watched"]
    assert (panel.critical_count, panel.high_count,
            panel.watched_count) == (1, 2, 2)


def test_a_hit_without_threat_level_is_watched():
    hit = _hits(1)[0]
    del hit["threat_level"]
    assert build_alert_panel([hit], {}, None).cards[0].tier == "watched"


def test_confidence_on_critical_and_high_and_recommendation_not_on_watched():
    panel = build_alert_panel(_hits(3), {}, None)
    critical, high, watched = panel.cards
    # Both cards state read support (the high card used to show "high read
    # support" whatever its reads); the watched card states none.
    assert critical.confidence == "HIGH" and high.confidence == "HIGH"
    assert watched.confidence is None
    low = build_alert_panel([dict(_hits(2)[1], reads=12)], {}, None)
    assert low.cards[0].tier == "high" and low.cards[0].confidence == "LOW"
    assert critical.recommendation == "Notify the safety officer"
    assert high.recommendation == "Notify the safety officer"
    assert watched.recommendation is None


def test_a_missing_recommendation_is_the_text_the_card_shows():
    # The view model carries the text the Dash card renders, so a client
    # renders it as is: the panel's default for a missing key, the threat
    # level's own action for an empty one.
    from nanometa_live.core.config.threat_levels import THREAT_LEVELS
    hits = _hits(2)
    for hit in hits:
        del hit["action_required"]
    critical, high = build_alert_panel(hits, {}, None).cards
    assert critical.recommendation == high.recommendation == \
        "Follow biosafety protocols"
    for hit in hits:
        hit["action_required"] = None
    critical, high = build_alert_panel(hits, {}, None).cards
    assert critical.recommendation == THREAT_LEVELS["critical"]["action"]
    assert high.recommendation == THREAT_LEVELS["high"]["action"]


def test_two_entries_on_one_database_node_share_one_attribution_key():
    # GTDB folds B. mallei into pseudomallei: both entries resolve to the
    # one database node, and only the first card may carry its key.
    hits = [
        {"name": "Burkholderia mallei", "taxid": 13373,
         "detected_taxid": 28450, "reads": 400, "abundance": 2.0,
         "threat_level": "critical"},
        {"name": "Burkholderia pseudomallei", "taxid": 28450,
         "detected_taxid": 28450, "reads": 400, "abundance": 2.0,
         "threat_level": "critical"},
    ]
    samples = {28450: [_sample("barcode03", 400)]}
    first, second = build_alert_panel(hits, samples, None).cards
    assert first.attribution_taxid == 28450
    assert second.attribution_taxid is None
    assert [s.sample for s in second.samples] == ["barcode03"]


def test_a_card_without_samples_has_no_attribution_key():
    assert build_alert_panel(_hits(1), {}, None).cards[0].attribution_taxid \
        is None


def _validation_file(results, sample, taxid):
    validation = results / "validation"
    validation.mkdir(parents=True)
    payload = {
        "pipeline_version": "1.12.0dev",
        "validation_method": "blast",
        "results": {sample: {str(taxid): {
            "taxid": taxid, "species": "Escherichia coli",
            "validation_method": "blast", "kraken_reads": 100,
            "extracted_reads": 100, "validated_reads": 92, "blast_hits": 92,
            "hit_rate": 0.92, "avg_identity": 96.4, "avg_coverage": 0.85,
            "validation_status": "confirmed",
        }}},
    }
    (validation / "validation_results.json").write_text(json.dumps(payload))


def test_validation_is_pending_when_validation_ran_for_other_taxids(tmp_path):
    _validation_file(tmp_path, "barcode01", 562)
    hits = _hits(2, tier="critical")
    hits[1]["taxid"] = hits[1]["detected_taxid"] = 562
    samples = {hits[0]["taxid"]: [_sample("barcode01", 300),
                                  _sample("barcode02", 20)],
               562: [_sample("barcode01", 90)]}
    unvalidated, validated = build_alert_panel(
        hits, samples, str(tmp_path)).cards
    assert unvalidated.validation == {
        "status": "pending", "identity": 0.0, "method": "",
        "n_validated": 0, "n_samples": 2,
    }
    assert validated.validation["status"] in ("confirmed", "validated")
    assert validated.validation["n_validated"] == 1


def test_no_validation_key_when_validation_never_ran(tmp_path):
    hits = _hits(1)
    samples = {hits[0]["taxid"]: [_sample("barcode01", 300)]}
    card = build_alert_panel(hits, samples, str(tmp_path)).cards[0]
    assert card.validation is None


def test_samples_carry_the_negative_control_flag():
    hits = _hits(1)
    samples = {hits[0]["taxid"]: [_sample("barcode01", 300),
                                  _sample("barcode16", 6, 0.02, is_nc=True)]}
    card = build_alert_panel(hits, samples, None).cards[0]
    assert [(s.sample, s.reads, s.abundance, s.is_negative_control)
            for s in card.samples] == [("barcode01", 300, 0.5, False),
                                       ("barcode16", 6, 0.02, True)]


def test_ambiguous_names_are_carried():
    hit = _hits(1)[0]
    hit["ambiguous_with"] = ["Burkholderia pseudomallei", ""]
    card = build_alert_panel([hit], {}, None).cards[0]
    assert card.ambiguous_with == ("Burkholderia pseudomallei",)


def test_nothing_above_threshold_is_the_empty_panel():
    assert build_alert_panel([], {}, None) == EMPTY_ALERT_PANEL
    assert EMPTY_ALERT_PANEL.total == 0 and EMPTY_ALERT_PANEL.error is None


def test_the_panel_does_not_change_the_hits_it_was_given():
    hits = _hits(3)
    before = json.dumps(hits, sort_keys=True)
    samples = {hits[0]["taxid"]: [_sample("barcode01", 300)]}
    build_alert_panel(hits, samples, None)
    assert json.dumps(hits, sort_keys=True) == before


# --------------------------------------------------------------------------- #
# gather_alert_panel and VerdictResult.dangerous
# --------------------------------------------------------------------------- #

_REPORT = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t10\tR\t1\troot\n"
    " 50.00\t500\t500\tS\t263\t    Francisella tularensis\n"
    " 39.00\t390\t390\tS\t562\t    Escherichia coli\n"
)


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
def results_tree_with_detection(_isolated, tmp_path):
    """Two barcodes carrying F. tularensis, watched at critical level."""
    from nanometa_live.core.watchlist.watchlist_manager import (
        WatchlistManager,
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
    with patch.object(WatchlistManager, "_save_toggle_state",
                      lambda self: None):
        manager = get_watchlist_manager()
        manager._entries.clear()
        manager._name_index.clear()
        manager.add_custom_entry({
            "taxid": 263, "name": "Francisella tularensis",
            "threat_level": "critical", "enabled": True,
            "alert_threshold": 10,
        })
        manager._loaded = True
        yield {"main_dir": str(results)}


results_tree = results_tree_with_detection


def _gather_verdict(cfg):
    from nanometa_live.viewmodels.verdict import gather_verdict
    return gather_verdict(config=cfg, status={}, dir_seen=True,
                          validation_has_results=False,
                          available_samples=None)


def _count(monkeypatch, target, only_sample):
    """Record calls of ``target`` for one sample, wherever it was imported.

    ``from x import f`` binds ``f`` in the importing module, so patching
    only the defining module would miss most callers.
    """
    module_name, attr = target.rsplit(".", 1)
    original = getattr(importlib.import_module(module_name), attr)
    calls = []

    def counting(main_dir, sample=None, *args, **kwargs):
        if sample == only_sample:
            calls.append(sample)
        return original(main_dir, sample, *args, **kwargs)

    for module in list(sys.modules.values()):
        try:
            bound = vars(module).get(attr)
        except TypeError:
            continue
        if bound is original:
            monkeypatch.setattr(module, attr, counting)
    return calls


def test_verdict_result_carries_the_hits_it_decided_on(
        results_tree_with_detection):
    result = _gather_verdict(results_tree_with_detection)
    assert result.descriptor.state == "ACTION_REQUIRED"
    assert isinstance(result.dangerous, tuple)
    assert [d["name"] for d in result.dangerous] == ["Francisella tularensis"]


def test_gather_never_loads_the_aggregate(monkeypatch, results_tree):
    cfg = results_tree
    result = _gather_verdict(cfg)
    calls = _count(
        monkeypatch,
        "nanometa_live.core.utils.classification_loaders.load_kraken_data",
        only_sample="All Samples")
    panel = gather_alert_panel(result, cfg)
    assert calls == []
    assert [c.name for c in panel.cards] == ["Francisella tularensis"]
    assert [s.sample for s in panel.cards[0].samples] == [
        "barcode01", "barcode02"]
    assert panel.error is None


def test_gather_with_no_hits_touches_nothing(monkeypatch, tmp_path):
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.viewmodels.verdict import VerdictResult

    def fail(*_a, **_kw):
        raise AssertionError("no hit, no attribution")

    monkeypatch.setattr(organisms_memo, "get_per_sample_organisms_cached",
                        fail)
    result = VerdictResult(descriptor=_standby_descriptor(),
                           main_dir=str(tmp_path))
    assert gather_alert_panel(result, {"main_dir": str(tmp_path)}) \
        is EMPTY_ALERT_PANEL


def test_gather_returns_an_error_panel_when_attribution_raises(
        monkeypatch, tmp_path, caplog):
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.viewmodels.verdict import VerdictResult

    def broken(*_a, **_kw):
        raise OSError("disk went away")

    monkeypatch.setattr(organisms_memo, "get_per_sample_organisms_cached",
                        broken)
    result = VerdictResult(descriptor=_standby_descriptor(),
                           main_dir=str(tmp_path),
                           dangerous=tuple(_hits(2)))
    with caplog.at_level("WARNING", logger="nanometa_live.viewmodels.alerts"):
        panel = gather_alert_panel(result, {"main_dir": str(tmp_path)},
                                   ["All Samples", "barcode01"])
    assert isinstance(panel, AlertPanel)
    assert [c.name for c in panel.cards] == [h["name"] for h in _hits(2)]
    assert all(c.samples == () for c in panel.cards)
    assert panel.error and "disk went away" in panel.error
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1


def test_gather_returns_an_error_panel_when_the_build_raises(tmp_path):
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.viewmodels.verdict import VerdictResult
    hit = dict(_hits(1)[0], reads="many")
    result = VerdictResult(descriptor=_standby_descriptor(),
                           main_dir=str(tmp_path), dangerous=(hit,))
    with patch("nanometa_live.app.utils.organisms_memo."
               "get_per_sample_organisms_cached", return_value={}):
        panel = gather_alert_panel(result, {"main_dir": str(tmp_path)},
                                   ["All Samples"])
    assert panel.cards == () and panel.error


def test_a_missing_name_is_never_none():
    hit = dict(_hits(1)[0], name=None, common_name=None)
    card = build_alert_panel([hit], {}, None).cards[0]
    assert card.name == "Unknown organism"
    assert card.common_name == ""


# --------------------------------------------------------------------------- #
# The API's cards show the sample rows the Dash cards show
# --------------------------------------------------------------------------- #

# A hit above threshold resolves through its NCBI taxid (1000) because its
# report taxid (2000) has no floored rows; a sub-threshold hit on report
# taxid 2000 resolves nothing, so the second look adds below-floor rows
# under 2000, which the first hit then finds first. The Dash panel gives
# the second look over both lists, so the API must as well.
_ABOVE = {"name": "Testus criticus", "taxid": 1000, "detected_taxid": 2000,
          "reads": 400, "abundance": 2.0, "threat_level": "critical"}
_BELOW = {"name": "Testus quietus", "taxid": 2000, "detected_taxid": 2000,
          "reads": 3, "abundance": 0.1, "threat_level": "moderate"}
_FLOORED = {1000: [_sample("barcode01", 400)]}
_BELOW_FLOOR = {2000: [dict(_sample("barcode02", 3),
                            below_discovery_floor=True)]}


def _second_look_patches():
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo

    def below_floor(_main_dir, _samples, taxids, _config=None):
        return {t: rows for t, rows in _BELOW_FLOOR.items() if t in taxids}

    return (
        patch.object(organisms_memo, "get_per_sample_organisms_cached",
                     return_value=_FLOORED),
        patch.object(dashboard_helpers, "resolve_below_floor_samples",
                     below_floor),
    )


def _dash_panel(tmp_path):
    """The AlertPanel the Dash callback renders for _ABOVE and _BELOW."""
    import pandas as pd
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from nanometa_live.app.tabs import dashboard_tab as dt

    app = make_callback_app(dt.register_dashboard_callbacks)
    panel_fn = get_callback_fn(app, "dashboard-pathogen-alert-container",
                               input_contains="results-fingerprint")
    kraken = pd.DataFrame({
        "%": [80.0], "cumul_reads": [800], "reads": [800], "rank": ["S"],
        "taxid": [1000], "name": ["Testus criticus"]})
    rendered = []
    memo, below = _second_look_patches()
    with memo, below, \
            patch.object(dt, "get_per_sample_organisms_cached",
                         return_value=_FLOORED), \
            patch.object(dt, "load_kraken_data", return_value=kraken), \
            patch.object(dt, "_check_pathogens_both",
                         return_value=([dict(_ABOVE)], [dict(_BELOW)])), \
            patch.object(dt, "render_alert_panel",
                         side_effect=lambda p: rendered.append(p) or (
                             None, {})), \
            patch.object(dt, "interval_tick_is_redundant",
                         return_value=False), \
            patch.object(dt, "interval_tick_debounced", return_value=False), \
            patch.object(dt, "ctx") as mock_ctx:
        mock_ctx.triggered_id = "results-fingerprint"
        panel_fn({"fp": "1"}, None, 1,
                 {"visualization_only": True, "main_dir": str(tmp_path)},
                 {}, ["All Samples", "barcode01", "barcode02"])
    (panel,) = rendered
    return panel


def test_api_cards_show_the_sample_rows_of_the_dash_cards(tmp_path):
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.viewmodels.verdict import VerdictResult

    dash = _dash_panel(tmp_path)
    result = VerdictResult(descriptor=_standby_descriptor(),
                           main_dir=str(tmp_path),
                           dangerous=(dict(_ABOVE),),
                           subthreshold=(dict(_BELOW),))
    memo, below = _second_look_patches()
    with memo, below:
        api = gather_alert_panel(result, {"main_dir": str(tmp_path)},
                                 ["All Samples", "barcode01", "barcode02"])
    assert [c.samples for c in api.cards] == [c.samples for c in dash.cards]
    assert [s.sample for s in api.cards[0].samples] == ["barcode02"]
    assert [c.name for c in api.cards] == ["Testus criticus"]


def test_verdict_result_carries_the_hits_below_threshold(
        results_tree_with_detection):
    from nanometa_live.core.watchlist.watchlist_manager import (
        WatchlistManager,
        get_watchlist_manager,
    )
    with patch.object(WatchlistManager, "_save_toggle_state",
                      lambda self: None):
        get_watchlist_manager().add_custom_entry({
            "taxid": 562, "name": "Escherichia coli",
            "threat_level": "moderate", "enabled": True,
            "alert_threshold": 100000,
        })
    result = _gather_verdict(results_tree_with_detection)
    assert isinstance(result.subthreshold, tuple)
    assert [d["name"] for d in result.subthreshold] == ["Escherichia coli"]
    assert [d["name"] for d in result.dangerous] == ["Francisella tularensis"]


def test_a_hidden_hit_without_a_name_is_listed_as_unnamed():
    hits = _hits(31)
    hits[30]["name"] = None
    panel = build_alert_panel(hits, {}, None)
    assert panel.overflow_names == ("?",)


# --------------------------------------------------------------------------- #
# The validation badge's words (validation_badge_text)
# --------------------------------------------------------------------------- #

_CONFIRMED = "Sequences confirmed by reference-genome comparison"
_PENDING = ("Validation has run for other detections in this run, but this "
            "one has not been confirmed yet. Click Validate on the Organisms "
            "tab to add it.")

# (summary, show_identity, label, detail): the words the Dash badge showed
# before the wording moved out of the component, written out as literals.
_BADGE_GOLDEN = [
    ({"status": "confirmed", "identity": 97.2, "method": "blast",
      "n_validated": 2, "n_samples": 3, "n_best": 2}, True,
     "Validated · 97% identity (in 2 of 3 samples)",
     f"{_CONFIRMED} . 2 of 3 samples have validation results . Method: blast"),
    ({"status": "confirmed", "identity": 97.2, "method": "blast",
      "n_validated": 2, "n_samples": 3, "n_best": 2}, False,
     "Validated (in 2 of 3 samples)",
     f"{_CONFIRMED} . 2 of 3 samples have validation results . Method: blast"),
    ({"status": "confirmed", "identity": 96.4, "method": "blast",
      "n_validated": 1, "n_samples": 1, "n_best": 1}, True,
     "Validated · 96% identity",
     f"{_CONFIRMED} . 1/1 samples have validation results . Method: blast"),
    ({"status": "validated", "identity": 0.0, "method": "",
      "n_validated": 0, "n_samples": 0}, True,
     "Validated", _CONFIRMED),
    ({"status": "partial", "identity": 88.6, "method": "minimap2",
      "n_validated": 1, "n_samples": 2}, True,
     "Partial · 89% identity",
     "Some samples confirmed; review per-sample detail . 1 of 2 samples "
     "have validation results . Method: minimap2"),
    ({"status": "uncertain", "identity": 91.0, "method": "blast",
      "n_validated": 2, "n_samples": 2, "n_best": 1}, True,
     "Partial · 91% identity (in 1 of 2 samples)",
     "Mixed validation outcome; review per-sample detail . 2/2 samples "
     "have validation results . Method: blast"),
    ({"status": "low", "identity": 50.0, "method": "blast",
      "n_validated": 2, "n_samples": 2, "n_best": 1}, True,
     "Not validated (in 1 of 2 samples)",
     "Below validation threshold; treat with caution . 2/2 samples have "
     "validation results . Method: blast"),
    ({"status": "failed", "identity": 0.0, "method": "blast",
      "n_validated": 1, "n_samples": 1, "n_best": 1}, True,
     "Validation failed",
     "Validation pipeline error; check pipeline logs . 1/1 samples have "
     "validation results . Method: blast"),
    ({"status": "pending", "identity": 0.0, "method": "",
      "n_validated": 0, "n_samples": 2}, True,
     "Pending",
     f"{_PENDING} . 0 of 2 samples have validation results"),
]


@pytest.mark.parametrize("summary,show_identity,label,detail", _BADGE_GOLDEN)
def test_badge_words_for_each_status(summary, show_identity, label, detail):
    from nanometa_live.viewmodels.alerts import validation_badge_text
    words = validation_badge_text(summary, show_identity=show_identity)
    assert (words.label, words.detail) == (label, detail)


@pytest.mark.parametrize("summary", [None, {}, {"status": "no_data"},
                                     {"identity": 97.0}, {"status": "odd"}])
def test_no_badge_words_without_a_known_status(summary):
    from nanometa_live.viewmodels.alerts import validation_badge_text
    assert validation_badge_text(summary) is None


def _span_text(node):
    children = getattr(node, "children", None)
    if children is None:
        return ""
    if isinstance(children, str):
        return children
    return "".join(c if isinstance(c, str) else _span_text(c)
                   for c in children)


@pytest.mark.parametrize("summary,show_identity,label,detail", _BADGE_GOLDEN)
def test_the_dash_badge_shows_the_same_words(summary, show_identity, label,
                                             detail):
    from nanometa_live.app.components.pathogen_alert import _validation_badge
    badge = _validation_badge(summary, show_identity=show_identity)
    assert _span_text(badge) == label
    assert badge.title == detail


@pytest.mark.parametrize("summary", [None, {}, {"status": "no_data"}])
def test_the_dash_badge_is_empty_without_a_known_status(summary):
    from nanometa_live.app.components.pathogen_alert import _validation_badge
    badge = _validation_badge(summary)
    assert getattr(badge, "children", None) is None
    assert getattr(badge, "title", None) is None


def test_every_worded_status_has_a_dash_appearance():
    from nanometa_live.app.components.pathogen_alert import (
        _VALIDATION_BADGE_STYLES,
    )
    from nanometa_live.viewmodels.alerts import _VALIDATION_BADGE_WORDS
    assert set(_VALIDATION_BADGE_STYLES) == set(_VALIDATION_BADGE_WORDS)
