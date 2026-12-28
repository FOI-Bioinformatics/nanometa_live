"""The Organisms page counts a watched family or genus as the verdict does
(design of 2026-12-11, decisions 4 and 8): the cards, the banner, the rank
a card names, the star's sentence and the API view agree with
``gather_verdict`` on the same trees, for NCBI, GTDB and no profile."""

from types import SimpleNamespace

import pytest

from tests.test_watched_taxa_above_species import (
    _entry, _row, _verdict, scene)  # noqa: F401  (scene is a fixture)

pytestmark = pytest.mark.unit

PROFILES = ["none", "ncbi", "gtdb"]


def S(taxid, name, cumul, depth=1):
    return _row("S", taxid, name, cumul, cumul, depth)


def G(taxid, name, cumul, depth=0):
    return _row("G", taxid, name, cumul, 0, depth)


def F(taxid, name, cumul, depth=0):
    return _row("F", taxid, name, cumul, 0, depth)


def _frame(results):
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    return load_kraken_data(str(results), "All Samples")


def _cards(results):
    from nanometa_live.app.tabs.main_tab_helpers import (
        get_all_watchlist_with_detection)
    return {c["name"]: c for c in get_all_watchlist_with_detection(
        _frame(results), []) if c["detected"]}


def _banner(results):
    from nanometa_live.app.tabs.main_tab_helpers import filter_detected_species
    return [(b["name"].strip(), b["reads"]) for b in filter_detected_species(
        _frame(results), [])]


def _view(results):
    from nanometa_live.viewmodels.organisms import gather_organisms
    return gather_organisms(
        config={"results_output_directory": str(results),
                "min_reads_for_validation": 10}, sample="All Samples")


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", PROFILES)
def test_a_family_card_counts_its_own_row(scene, profile):
    _m, results, _c = scene(
        [_entry("Adenoviridae", 10508)],
        {"barcode01": [F(10508, "Adenoviridae", 1800),
                       S(1, "Human mastadenovirus C", 1800)]}, profile)
    assert _cards(results)["Adenoviridae"]["reads"] == 1800
    assert _cards(results)["Adenoviridae"]["rank"] == "F"


@pytest.mark.parametrize("profile", PROFILES)
def test_an_alternative_name_does_not_count_a_genus_row(scene, profile):
    zaire = _entry("Orthoebolavirus zairense", 3052462, "critical", 1,
                   names_alt=["Ebolavirus"])
    _m, results, _c = scene(
        [zaire], {"barcode01": [G(3044781, "Ebolavirus", 400),
                                S(186540, "Sudan ebolavirus", 400)]}, profile)
    assert _cards(results) == {}


@pytest.mark.parametrize("profile", ["ncbi", "gtdb", "none"])
@pytest.mark.parametrize("how", ["mapping", "db_taxid"])
def test_a_genus_node_reached_by_mapping_or_db_taxid_counts_nothing(
        scene, profile, how):
    mapping = ({1392: SimpleNamespace(db_taxid=1386)}
               if how == "mapping" else {})
    extra = {"db_taxid": 1386} if how == "db_taxid" else {}
    _m, results, _c = scene(
        [_entry("Bacillus anthracis", 1392, "critical", 1, **extra)],
        {"barcode01": [G(1386, "Bacillus", 5000),
                       S(1423, "Bacillus subtilis", 5000)]}, profile, mapping)
    assert _cards(results) == {}


@pytest.mark.parametrize("profile", PROFILES)
def test_the_larger_of_the_own_row_and_the_species_row_is_counted(
        scene, profile):
    entries = [_entry("Norovirus", 142786, names_alt=["Norwalk virus"])]
    _m, results, _c = scene(
        entries, {"barcode01": [G(142786, "Norovirus", 1000),
                                S(11983, "Norwalk virus", 900)]}, profile)
    assert (_cards(results)["Norovirus"]["reads"],
            _cards(results)["Norovirus"]["rank"]) == (1000, "G")
    _m, results, _c = scene(
        entries, {"barcode01": [G(142786, "Norovirus", 800),
                                S(11983, "Norwalk virus", 900)]}, profile)
    assert (_cards(results)["Norovirus"]["reads"],
            _cards(results)["Norovirus"]["rank"]) == (900, "S")


@pytest.mark.parametrize("profile", PROFILES)
def test_a_species_entry_still_counts_its_species_row(scene, profile):
    _m, results, _c = scene(
        [_entry("Rotavirus A", 28875)],
        {"barcode01": [G(10912, "Rotavirus", 500),
                       S(28875, "Rotavirus A", 450)]}, profile)
    assert _cards(results)["Rotavirus A"]["reads"] == 450


# --------------------------------------------------------------------------- #
# Banner
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", PROFILES)
def test_the_banner_lists_a_watched_family_once(scene, profile):
    _m, results, _c = scene(
        [_entry("Adenoviridae", 10508)],
        {"barcode01": [F(10508, "Adenoviridae", 1800),
                       S(1, "Human mastadenovirus C", 1800)]}, profile)
    assert _banner(results) == [("Adenoviridae", 1800)]


@pytest.mark.parametrize("profile", PROFILES)
def test_the_banner_lists_one_entry_once_where_the_card_counts_it_once(
        scene, profile):
    entries = [_entry("Norovirus", 142786, names_alt=["Norwalk virus"])]
    _m, results, _c = scene(
        entries, {"barcode01": [G(142786, "Norovirus", 1000),
                                S(11983, "Norwalk virus", 900)]}, profile)
    assert _banner(results) == [("Norovirus", 1000)]
    _m, results, _c = scene(
        entries, {"barcode01": [G(142786, "Norovirus", 800),
                                S(11983, "Norwalk virus", 900)]}, profile)
    assert _banner(results) == [("Norwalk virus", 900)]


def test_the_banner_footnote_is_true():
    from nanometa_live.viewmodels.organisms import WATCHED_BANNER_FOOTNOTE
    assert "species rank" not in WATCHED_BANNER_FOOTNOTE


# --------------------------------------------------------------------------- #
# The rank a card names, and the row list's mark
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", PROFILES)
def test_a_card_names_the_rank_of_the_row_it_counts(scene, profile):
    _m, results, _c = scene(
        [_entry("Adenoviridae", 10508), _entry("Rotavirus A", 28875),
         _entry("Norovirus", 142786)],
        {"barcode01": [F(10508, "Adenoviridae", 1800),
                       G(10912, "Rotavirus", 500),
                       S(28875, "Rotavirus A", 450)]}, profile)
    view = _view(results)
    labels = {w.name: w.rank_label for w in view.watched}
    assert labels["Adenoviridae"] == "Family"
    assert labels["Rotavirus A"] == "Species"
    assert labels["Norovirus"] == "Species"  # not detected: as before
    assert {r.name for r in view.rows if r.watched} == {
        "Adenoviridae", "Rotavirus A"}


@pytest.mark.parametrize("profile", PROFILES)
def test_the_view_agrees_with_the_verdict(scene, profile):
    entries = [_entry("Adenoviridae", 10508), _entry("Norovirus", 142786),
               _entry("Orthoebolavirus zairense", 3052462, "critical", 1,
                      names_alt=["Ebolavirus"]),
               _entry("Bacillus anthracis", 1392, "critical", 1,
                      db_taxid=1386)]
    rows = [F(10508, "Adenoviridae", 1800), G(142786, "Norovirus", 1000),
            S(11983, "Norwalk virus", 1000),
            G(3044781, "Ebolavirus", 400), S(186540, "Sudan ebolavirus", 400),
            G(1386, "Bacillus", 5000), S(1423, "Bacillus subtilis", 5000)]
    _m, results, _c = scene(entries, {"barcode01": rows}, profile)
    verdict = sorted((d["name"], d["reads"])
                     for d in _verdict(results).dangerous)
    view = _view(results)
    cards = sorted((w.name, w.reads) for w in view.watched if w.detected)
    assert cards == verdict
    assert sorted((n, r) for n, r in _banner(results)) == verdict
    from nanometa_live.core.export.watchlist_screen import EntryRowResolver
    frame = _frame(results)
    resolver = EntryRowResolver(
        _m.get_active_entries().values(), [frame], _c)
    report = []
    for entry in _m.get_active_entries().values():
        rows = resolver.rows_for(frame, entry)
        if not rows.empty:
            report.append((entry.name, int(rows["cumul_reads"].max())))
    assert sorted(report) == verdict


# --------------------------------------------------------------------------- #
# The star
# --------------------------------------------------------------------------- #

def test_the_star_sentence_says_where_a_family_is_watched():
    from nanometa_live.viewmodels.organism_watch import ABOVE_SPECIES
    text = ABOVE_SPECIES.format(name="X", rank="a family")
    assert "Add Custom Species" in text and "Watchlist" in text
    assert "cannot be watched here" not in text
    assert "species only" not in text


# --------------------------------------------------------------------------- #
# A family added by hand through the service
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", PROFILES)
def test_a_family_added_through_the_service_is_counted_by_the_verdict(
        scene, monkeypatch, profile):
    from nanometa_live.core.watchlist import service as service_module
    from tests.organism_trees import service_for
    manager, results, _c = scene(
        [_entry("Rotavirus A", 28875)],
        {"barcode01": [F(10508, "Adenoviridae", 1800),
                       S(1, "Human mastadenovirus C", 1800)]}, profile)
    service = service_for(manager)
    monkeypatch.setattr(service_module, "_service", service)
    outcome = service.add_custom({"name": "Adenoviridae", "taxid": 10508,
                                  "threat_level": "high",
                                  "alert_threshold": 10})
    assert outcome.ok, outcome.sentence
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()
    assert [(d["name"], d["reads"])
            for d in _verdict(results).dangerous] == [("Adenoviridae", 1800)]
    assert _cards(results)["Adenoviridae"]["reads"] == 1800


@pytest.mark.parametrize("profile", PROFILES)
def test_a_species_row_another_entry_matches_stays_in_the_banner(
        scene, profile):
    entries = [_entry("Norovirus", 142786, names_alt=["Norwalk virus"]),
               _entry("Norwalk virus", 11983)]
    _m, results, _c = scene(
        entries, {"barcode01": [G(142786, "Norovirus", 500),
                                S(11983, "Norwalk virus", 450)]}, profile)
    assert sorted(_banner(results)) == [("Norovirus", 500),
                                        ("Norwalk virus", 450)]
