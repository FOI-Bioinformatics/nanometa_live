"""A watched card agrees with the verdict when no taxid mapping is loaded.

Final review of plan 3b, finding C1. The watched cards read the database's
profile (``taxids_are_ncbi``, ``generates_gtdb_variants``) from the process's
taxid mapping collection. That collection is None in the background worker
that builds Dash's Organisms page (``update_main_results``), and in the main
process until a collection is loaded. The cards' name step also tried the
entry's own name only, where the verdict's matcher indexes ``names_alt``.

So a report row "Candidozyma auris" (40 reads) against the shipped entry
"Candida auris" (``names_alt`` holds the new name, threat critical) read
NOT DETECTED on the card while ``check_organisms_split`` put it above its
threshold. These tests run with the real profile readers: no reader is
patched, the mapping collection is set (or left None) as the process would
hold it.
"""

import os
import time
from types import SimpleNamespace

import pytest

from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.taxonomy.database_profile import (
    DatabaseProfile, Nomenclature,
)
from nanometa_live.core.watchlist import watchlist_manager as wm

pytestmark = pytest.mark.unit

#: As shipped in clinical_pathogens.yaml and wastewater_surveillance.yaml.
ENTRIES = [
    {"taxid": 498019, "name": "Candida auris",
     "names_alt": ["Candida_auris", "Candidozyma auris"],
     "threat_level": "critical", "alert_threshold": 5},
    {"taxid": 2697049, "name": "Betacoronavirus pandemicum",
     "names_alt": ["SARS-CoV-2",
                   "Severe acute respiratory syndrome coronavirus 2"],
     "threat_level": "critical", "alert_threshold": 5},
    # No names_alt: on an NCBI database only its taxid finds the row.
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "critical",
     "alert_threshold": 5},
]

#: (taxid, name, reads): two rows under a name only ``names_alt`` holds,
#: and one under a name no entry holds, on the entry's NCBI taxid.
ROWS = [(498019, "Candidozyma auris", 40),
        (2697049, "Severe acute respiratory syndrome coronavirus 2", 30),
        (632, "Renamedia pestoides", 25)]

NCBI = SimpleNamespace(mappings={}, profile=DatabaseProfile(
    taxids_are_ncbi=True, nomenclature=Nomenclature.NCBI))


def _report_text(rows):
    total = sum(r for _t, _n, r in rows) + 1000
    lines = [f"{100 * 1000 / total:6.2f}\t1000\t1000\tU\t0\tunclassified",
             f"{100 * (total - 1000) / total:6.2f}\t{total - 1000}\t0\tR\t1"
             f"\troot"]
    lines += [f"{100 * r / total:6.2f}\t{r}\t{r}\tS\t{t}\t  {n}"
              for t, n, r in rows]
    return "\n".join(lines) + "\n"


@pytest.fixture
def results(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    from tests.organism_trees import build_watchlist_manager

    def clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(taxid_mapping, "_mapping_collection", None)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager(
        [dict(e, enabled=True) for e in ENTRIES]))
    root = tmp_path / "results"
    kraken = root / "kraken2"
    kraken.mkdir(parents=True)
    report = kraken / "barcode01.kraken2.report.txt"
    report.write_text(_report_text(ROWS))
    old = time.time() - 60
    for path in (report, kraken, root):
        os.utime(path, (old, old))
    clear()
    yield root
    clear()


def _config(root):
    return {"results_output_directory": str(root),
            "min_reads_for_validation": 10}


def _verdict_found(root):
    """{entry name: reads} the verdict's matcher found, either side of the
    threshold, in this process's state."""
    from nanometa_live.viewmodels.verdict import gather_verdict
    result = gather_verdict(
        config=_config(root), status={"running": False, "completed": True},
        dir_seen=True, validation_has_results=False,
        available_samples=["barcode01"])
    return {a["name"]: a["reads"]
            for a in list(result.dangerous) + list(result.subthreshold)}


def _cards(root, **kwargs):
    from nanometa_live.viewmodels.organisms import gather_organisms
    view = gather_organisms(config=_config(root), sample="barcode01",
                            main_dir=str(root), **kwargs)
    return {w.name: (w.detected, w.reads) for w in view.watched}


def _found(cards):
    return {name: reads for name, (detected, reads) in cards.items()
            if detected}


def test_the_matcher_finds_the_alternative_names_with_no_collection(results):
    """The reviewer's probe, verdict side: no collection loaded."""
    assert _verdict_found(results) == {
        "Candida auris": 40, "Betacoronavirus pandemicum": 30}


def test_main_process_before_a_collection_loads(results):
    """The main process (the API's Organisms page, and Dash's builders
    before a database is scanned) with no mapping collection."""
    cards = _cards(results)
    assert cards["Candida auris"] == (True, 40)
    assert _found(cards) == _verdict_found(results)


def _worker(monkeypatch):
    """The worker's state: an empty manager singleton and no collection.
    Returns the entries snapshot the main process mirrored first."""
    from nanometa_live.core.watchlist.snapshot import (
        watchlist_entries_snapshot)
    snapshot = watchlist_entries_snapshot(None)
    monkeypatch.setattr(wm, "_watchlist_manager", wm.WatchlistManager())
    monkeypatch.setattr(taxid_mapping, "_mapping_collection", None)
    return snapshot


def test_a_worker_with_an_empty_collection_finds_the_alternative_names(
        results, monkeypatch):
    verdict = _verdict_found(results)
    snapshot = _worker(monkeypatch)
    cards = _cards(results, entries_snapshot=snapshot)
    assert cards["Candida auris"] == (True, 40)
    assert _found(cards) == verdict


def test_a_worker_takes_the_main_process_profile(results, monkeypatch):
    """With an NCBI profile loaded in the main process, the verdict finds
    Y. pestis by its taxid alone. The worker holds no collection, so it
    must take the profile the main process read."""
    from nanometa_live.core.taxonomy.database_profile import (
        loaded_database_flags)
    monkeypatch.setattr(taxid_mapping, "_mapping_collection", NCBI)
    verdict = _verdict_found(results)
    assert verdict["Yersinia pestis"] == 25
    profile = loaded_database_flags()
    snapshot = _worker(monkeypatch)
    cards = _cards(results, entries_snapshot=snapshot, profile=profile)
    assert _found(cards) == verdict


def test_the_dash_gate_hands_the_profile_to_the_worker(results, monkeypatch):
    """Dash: the main-process gate writes the profile into the due Store,
    and the background worker's view is built from it."""
    from unittest.mock import MagicMock, patch
    from nanometa_live.app.tabs import main_tab
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    from tests.dash_test_utils import get_callback_fn, make_callback_app

    monkeypatch.setattr(taxid_mapping, "_mapping_collection", NCBI)
    verdict = _verdict_found(results)
    app = make_callback_app(register_main_callbacks)
    gate = get_callback_fn(app, "main-results-due")
    fake_ctx = MagicMock(triggered_id="results-fingerprint",
                         triggered_prop_ids={
                             "results-fingerprint.data": "results-fingerprint"})
    with patch.object(main_tab, "ctx", fake_ctx):
        due = gate({"fp": "a"}, None, "barcode01", [], 1, None, None)
    assert due["profile"] == {"taxids_are_ncbi": True,
                              "generates_gtdb_variants": False}

    snapshot = _worker(monkeypatch)
    worker = get_callback_fn(app, "organism-cards-container")
    seen = {}
    real = main_tab.gather_organisms

    def spy(**kwargs):
        view = real(**kwargs)
        seen["cards"] = {w.name: w.reads for w in view.watched if w.detected}
        return view

    monkeypatch.setattr(main_tab, "gather_organisms", spy)
    worker(due, "fp", 1, "barcode01", [], 20, 0, ["S"],
           _config(results), {"running": False}, None, None, snapshot)
    assert seen["cards"] == verdict


def test_the_watched_banner_counts_the_alternative_names(results):
    from nanometa_live.viewmodels.organisms import gather_organisms
    view = gather_organisms(config=_config(results), sample="barcode01",
                            main_dir=str(results))
    assert view.watched_banner is not None
    assert set(view.watched_banner.names) == {
        "Candidozyma auris",
        "Severe acute respiratory syndrome coronavirus 2"}


def test_a_row_another_entry_names_exactly_is_that_entrys(results,
                                                          monkeypatch):
    """The verdict's exact tier outranks its alternative-name tier: with
    "Candidozyma auris" itself watched (the clinical-fungi example), the
    row is that entry's, and the "Candida auris" card does not claim it."""
    from tests.organism_trees import build_watchlist_manager
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([
        dict(ENTRIES[0], enabled=True),
        {"taxid": 4900019, "name": "Candidozyma auris",
         "names_alt": ["Candida auris"], "threat_level": "critical",
         "alert_threshold": 5, "enabled": True}]))
    verdict = _verdict_found(results)
    assert verdict == {"Candidozyma auris": 40}
    assert _found(_cards(results)) == verdict


def _gate(app_fn, ctx_kind, rendered_fp, due):
    from unittest.mock import MagicMock, patch
    from nanometa_live.app.tabs import main_tab
    prop = {"interval": {"update-interval.n_intervals": "update-interval"},
            "fingerprint": {"results-fingerprint.data": "results-fingerprint"}
            }[ctx_kind]
    fake_ctx = MagicMock(triggered_id=next(iter(prop.values())),
                         triggered_prop_ids=prop)
    with patch.object(main_tab, "ctx", fake_ctx):
        return app_fn({"fp": "a"}, None, "barcode01", [], 2, rendered_fp, due)


def test_a_profile_change_alone_reaches_an_idle_organisms_page(monkeypatch):
    """Re-review minor 1: the gate bumped only on news or a changed
    fingerprint, so a profile that changed after the first build (the
    mappings loaded after the first render, a Scan Database, an override)
    never reached a quiet page. An idle tick whose flags differ from the
    ones the page was built with bumps the Store; one whose flags are the
    same is still skipped."""
    from dash.exceptions import PreventUpdate
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    monkeypatch.setattr(taxid_mapping, "_mapping_collection", None)
    app = make_callback_app(register_main_callbacks)
    gate = get_callback_fn(app, "main-results-due")
    built = _gate(gate, "fingerprint", None, None)
    assert built["profile"] == {"taxids_are_ncbi": False,
                                "generates_gtdb_variants": True}
    with pytest.raises(PreventUpdate):
        _gate(gate, "interval", "a", built)

    monkeypatch.setattr(taxid_mapping, "_mapping_collection", NCBI)
    bumped = _gate(gate, "interval", "a", built)
    assert bumped["n"] == built["n"] + 1
    assert bumped["profile"] == {"taxids_are_ncbi": True,
                                 "generates_gtdb_variants": False}
    with pytest.raises(PreventUpdate):
        _gate(gate, "interval", "a", bumped)
