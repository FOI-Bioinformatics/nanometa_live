"""The Dash Organisms tab is rendered from the Organisms view.

``update_main_results`` gathers one ``OrganismsView`` and renders it; the
HTTP API serialises the same view. The cards, counts, banner, caveat and
every state without rows that the Dash tab shows must therefore be what the
API response states for the same sample and filters.

Rendering from the view changes a few things in today's tab, each reviewed
as a correction (ledger, Tasks 3, 6 and 7); each is pinned below under
"Corrections".
"""

import inspect
import itertools
from pathlib import Path

import dash_bootstrap_components as dbc
import pytest
from dash import html
from fastapi.testclient import TestClient

from nanometa_live.app.tabs import main_tab
from nanometa_live.viewmodels import organisms as om
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.organism_trees import (
    WatchedTaxon, backdate, build_watchlist_manager, watchlist_entries,
    write_blast_result, write_results_tree,
)
from tests.test_reports_helpers import _all_text, _walk

pytestmark = pytest.mark.unit


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


@pytest.fixture
def wm(monkeypatch, tmp_path):
    """Loader and watchlist state isolated; yields the watchlist module."""
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from nanometa_live.core.watchlist import watchlist_manager
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager)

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
    yield watchlist_manager
    clear()


def _install(monkeypatch, wm_module, watched):
    manager = build_watchlist_manager(watchlist_entries(watched))
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)
    return manager


@pytest.fixture(scope="module")
def app():
    return make_callback_app(main_tab.register_main_callbacks)


#: 24 detected watched organisms (more than the card cap of 20), every
#: third one grafted (its NCBI taxid differs from its database node), and
#: three watched organisms absent from the reports.
_LEVELS = ("critical", "high", "moderate", "low")
WATCHED = tuple(
    WatchedTaxon(4_000_000 + i, f"Watched organism {i:03d}", 40 + 13 * i,
                 ncbi_taxid=(1392 + i if i % 3 == 0 else None),
                 threat_level=_LEVELS[i % 4], use_db_taxid=True)
    for i in range(24)
) + tuple(
    WatchedTaxon(4_100_000 + j, f"Absent organism {j}", 0,
                 threat_level="high", use_db_taxid=True)
    for j in range(3)
)

#: BLAST results for barcode01 in three levels (validated, partial, low).
_BLAST_FRACTIONS = {WATCHED[0].taxid: 0.9, WATCHED[1].taxid: 0.6,
                    WATCHED[2].taxid: 0.2}


def _write_tree(root):
    results = write_results_tree(root, ["barcode01", "barcode02"], 300, 40,
                                 10, seed=11, subspecies=60, watched=WATCHED)
    reads = {w.taxid: w.reads for w in WATCHED}
    for taxid, fraction in _BLAST_FRACTIONS.items():
        write_blast_result(results, "barcode01", taxid, reads[taxid],
                           int(round(reads[taxid] * fraction)))
    backdate(results)
    return results


@pytest.fixture
def tree(wm, monkeypatch, tmp_path):
    manager = _install(monkeypatch, wm, WATCHED)
    results = _write_tree(tmp_path / "t")
    config = {"main_dir": str(results), "blast_validation": True,
              "min_reads_for_validation": 10}
    return results, config, manager


# --------------------------------------------------------------------------- #
# The two paths
# --------------------------------------------------------------------------- #

def _api(config, sample):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    session = ConfigService(dict(config) if config else None, backend=backend)
    hub = StateHub(backend, session)
    client = TestClient(create_api(backend, session, hub))
    path = ("/api/v1/organisms" if sample is None
            else f"/api/v1/samples/{sample}/organisms")
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()["view"]


def _store(manager):
    """``main-watchlist-store`` as ``sync_watchlist`` writes it."""
    from nanometa_live.app.tabs.main_tab import _watchlist_store_data
    return _watchlist_store_data(manager)


def _dash(app, config, sample, ranks, min_ab, top, *, store=(),
          snapshot=None, cache=None, available=None, mapping=None):
    fn = get_callback_fn(app, "organism-cards-container")
    args = [{"n": 1}, "fp", 1, sample, list(store), top, min_ab, ranks,
            config, {"running": False}, cache, None, snapshot]
    if available is not None or mapping is not None:
        args += [available, mapping]
    return fn(*args)


def _sample_stores(results):
    """``available-samples`` and ``sample-file-mapping`` as the selector
    callback writes them (the mapping in its slim, presence-only form)."""
    from nanometa_live.app.callbacks.samples import slim_file_mapping
    from nanometa_live.core.utils.sample_detector import (
        get_available_samples, get_sample_file_mapping)
    return (get_available_samples(str(results)),
            slim_file_mapping(get_sample_file_mapping(str(results))))


def _find(component, ident):
    return next((n for n in _walk(component)
                 if getattr(n, "id", None) == ident), None)


def _cards(component):
    """The OrganismCards in ``component``, in order."""
    def is_card(node):
        return isinstance(node, dbc.Card) and any(
            isinstance(getattr(n, "id", None), dict)
            and n.id.get("type") == "confidence-badge" for n in _walk(node))
    return [n for n in _walk(component) if is_card(n)]


def _dash_cards(app, out):
    """Every card the tab can show: the visible ones and those its Show more
    and Not Detected controls build, in screen order."""
    watched_box, organisms_box = out[7], out[1]
    opened = []
    for box, store_id, output, trigger in (
            (watched_box, "watched-cards-overflow-data",
             "watched-cards-overflow", "show-more-watched-btn"),
            (watched_box, "not-detected-species-store",
             "not-detected-collapse", "not-detected-collapse-btn"),
            (organisms_box, "organism-cards-overflow-data",
             "organism-cards-overflow", "show-more-organisms-btn")):
        store = _find(box, store_id)
        if store is None:
            opened.append([])
            continue
        toggle = get_callback_fn(app, output, input_contains=trigger)
        opened.append(_cards(toggle(1, False, store.data)[1]))
    visible_watched = _cards(watched_box)
    return (visible_watched + opened[0] + opened[1]
            + _cards(organisms_box) + opened[2])


def _strings(node):
    out = []
    for n in _walk(node):
        children = getattr(n, "children", None)
        if isinstance(children, str):
            out.append(children)
        elif isinstance(children, (list, tuple)):
            out.extend(c for c in children if isinstance(c, str))
    return [s for s in out if s]


def _card_fields(card):
    """(name, status, reads, abundance, support, rank line, badges)."""
    nodes = list(_walk(card))
    name = next(n.children for n in nodes if isinstance(n, html.H5))
    status = next((n.children for n in nodes if isinstance(n, dbc.Badge)
                   and n.children in ("DETECTED", "NOT DETECTED")), None)
    reads = "".join(_strings(next(
        n for n in nodes if isinstance(n, html.Div)
        and (getattr(n, "style", None) or {}).get("fontSize") == "14px")))
    abundance = next(n.children for n in nodes if isinstance(n, html.Small)
                     and (getattr(n, "style", None) or {}).get("marginTop") == "4px")
    support = "".join(_strings(next(
        n for n in nodes if isinstance(getattr(n, "id", None), dict)
        and n.id.get("type") == "confidence-badge")))
    rank = next((n.children for n in nodes if isinstance(n, html.Small)
                 and isinstance(n.children, str)
                 and n.children.startswith("Identified at")), None)
    badges = []
    for n in nodes:
        if isinstance(n, html.Div) and (getattr(n, "className", None) or "").startswith(
                "d-flex align-items-center mt-"):
            badges.extend(_strings(n))
    threat = next(((n.children, n.title) for n in nodes
                   if isinstance(n, dbc.Badge) and getattr(n, "title", None)),
                  None)
    buttons = tuple(n.id for n in nodes if isinstance(n, dbc.Button)
                    and isinstance(getattr(n, "id", None), dict)
                    and n.id.get("type") in ("organism-view-report",
                                             "toggle-watch",
                                             "toggle-watch-entry"))
    return (name, status, reads, abundance, support, rank, badges, threat,
            buttons)


def _api_fields(row, view, watched):
    detected = row["detected"] if watched else True
    if watched:
        status = row["status_label"]
        rank = (f"Identified at {row['rank_label']} level" if detected
                else None)
        badges = row["validation"]
        flat = ([badges[0]["label"], badges[0]["detail"]] if len(badges) == 1
                else [t for b in badges
                      for t in (b["method"], b["label"], b["detail"])])
    else:
        status, flat = None, []
        rank = f"Identified at {view['rank_labels'][row['rank']]} level"
    reads = (f"{row['reads']:,} DNA sequences identified" if detected
             else "Not detected in this sample")
    abundance = (f"{row['abundance_text']} of all DNA sequences" if detected
                 else "Not detected")
    support = view["read_support_labels"][row["read_support"]]
    threat = ((row["threat_label"], row["threat_meaning"]) if watched
              else None)
    if watched and row.get("entry_key") is not None:
        # A watched card is keyed by its watchlist entry (fix round 3 of
        # plan 3b Task 5): its star toggles that entry.
        buttons = ({"type": "organism-view-report",
                    "taxid": f"entry:{row['entry_key']}"},
                   {"type": "toggle-watch-entry", "key": row["entry_key"]})
    else:
        buttons = ({"type": "organism-view-report", "taxid": row["taxid"]},)
        if watched or row["watched"] or row["rank"] in view["watch_ranks"]:
            buttons += ({"type": "toggle-watch", "taxid": row["taxid"]},)
    return (row["name"], status, reads, abundance, support, rank, flat,
            threat, buttons)


def _selected(view, ranks, min_ab, top):
    rows = [om.OrganismRow(**r) for r in view["rows"]]
    return om.select_organism_rows(
        rows, *om.normalise_organism_filters(ranks, min_ab, top))


def _api_cards(view, ranks, min_ab, top):
    watched = view["watched"]
    detected = [w for w in watched if w["detected"]]
    undetected = [w for w in watched if not w["detected"]]
    by_taxid = {r["taxid"]: r for r in view["rows"]}
    ordered = [by_taxid[s.taxid] for s in _selected(view, ranks, min_ab, top)
               if not s.watched]
    return ([_api_fields(w, view, True) for w in detected + undetected]
            + [_api_fields(r, view, False) for r in ordered])


FILTERS = [(None, None, None), (["S", "S1", "G"], 0, 50), (["S1"], 0, 30),
           (["G", "F"], 0.5, 100)]


# --------------------------------------------------------------------------- #
# The same cards, counts and states
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("sample", [None, "barcode01"])
def test_dash_and_api_show_the_same_cards(app, tree, sample):
    _results, config, manager = tree
    view = _api(config, sample)
    assert view["state"] == "ok"
    store = _store(manager)
    seen_levels, seen_subspecies = set(), False
    for ranks, min_ab, top in FILTERS:
        out = _dash(app, config, sample, ranks, min_ab, top, store=store)
        dash_cards = [_card_fields(c) for c in _dash_cards(app, out)]
        assert dash_cards == _api_cards(view, ranks, min_ab, top), (
            ranks, min_ab, top)
        seen_subspecies |= any(f[5] == "Identified at Subspecies level"
                               for f in dash_cards)
        seen_levels |= {b["level"] for w in view["watched"]
                        for b in w["validation"]}
    # What the tree was built to exercise is there.
    assert sum(w["detected"] for w in view["watched"]) == 24
    assert len(view["watched"]) == 27
    assert seen_subspecies
    if sample == "barcode01":
        assert {"validated", "partial", "failed"} <= seen_levels


def _summary_strings(out):
    return _strings(out[0])


@pytest.mark.parametrize("sample", [None, "barcode01"])
@pytest.mark.parametrize("floor", [10, 10 ** 9])
def test_dash_and_api_agree_on_counts_banner_and_caveat(app, tree, sample,
                                                       floor):
    _results, config, manager = tree
    config = dict(config, min_reads_for_validation=floor)
    view = _api(config, sample)
    for ranks, min_ab, top in FILTERS:
        out = _dash(app, config, sample, ranks, min_ab, top,
                    store=_store(manager))
        selected = _selected(view, ranks, min_ab, top)
        assert out[3] == out[4] == str(len(selected))
        assert out[2] == [{"name": r.name, "taxid": r.taxid, "rank": r.rank,
                           "reads": r.reads,
                           "abundance": round(r.abundance, 2)}
                          for r in selected]
        assert out[8] == f"{view['watched_detected']}/{view['watched_total']}"
        assert out[6] == {"display": "block"}
        summary = _summary_strings(out)
        for text in (str(view["organisms_found"]), f"{view['total_reads']:,}",
                     view["classification_rate_text"], selected[0].name,
                     f"({selected[0].abundance_text})"):
            assert text in summary, (text, summary)
        watched_text = _all_text(out[7])
        assert f"Detected ({view['watched_detected']})" in watched_text
        n_absent = view["watched_total"] - view["watched_detected"]
        assert f"Not Detected ({n_absent})" in watched_text
        alerts = [n for n in _walk(out[7]) if isinstance(n, dbc.Alert)]
        if view["not_detected_caveat"] is None:
            assert alerts == []
        else:
            assert [view["not_detected_caveat"]] == [
                s for a in alerts for s in _strings(a)]
    assert (view["not_detected_caveat"] is None) == (floor == 10)
    banner = view["watched_banner"]
    strong = next(n for n in _walk(out[5]) if isinstance(n, html.Strong))
    small = next(n for n in _walk(out[5]) if isinstance(n, html.Small))
    body = ", ".join(banner["names"]) + (
        f" {banner['more']}" if banner["more"] else "")
    assert strong.children == banner["headline"]
    assert body in out[5].children
    assert small.children == banner["footnote"]


def _garbled_tree(root):
    kraken = root / "results" / "kraken2"
    kraken.mkdir(parents=True)
    (kraken / "barcode09.kraken2.report.txt").write_text(
        "this is not a kraken2 report at all\n")
    backdate(root / "results")
    return root / "results"


def _non_ok_cases(tmp_path):
    missing = {"main_dir": str(tmp_path / "missing")}
    garbled = {"main_dir": str(_garbled_tree(tmp_path / "g"))}
    return [("no_results", missing, None), ("not_measured", garbled,
                                            "barcode09")]


@pytest.mark.parametrize("case", [0, 1, 2])
def test_dash_and_api_agree_on_every_non_ok_state(app, wm, monkeypatch,
                                                  tmp_path, case):
    manager = _install(monkeypatch, wm, WATCHED[:3])
    if case == 2:
        state, config = "error", {"main_dir": str(_write_tree(tmp_path / "e"))}
        sample = None

        def fail(*_a, **_k):
            raise RuntimeError("the report could not be opened")
        monkeypatch.setattr(om, "load_kraken_data", fail)
    else:
        state, config, sample = _non_ok_cases(tmp_path)[case]
    view = _api(config, sample)
    assert view["state"] == state
    out = _dash(app, config, sample, None, None, None, store=_store(manager))
    summary = _all_text(out[0])
    assert view["title"] in summary and view["message"] in summary
    assert out[2] == [] and out[3] == out[4] == "0"
    assert out[5] is None and out[6] == {"display": "none"}
    # Correction: a state without rows still counts the watched entries.
    assert out[8] == f"0/{view['watched_total']}" == "0/3"


def test_update_main_results_makes_one_view(app, tree, monkeypatch):
    _results, config, manager = tree
    calls = []
    real = om.gather_organisms

    def counting(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    def forbidden(*_a, **_k):
        raise AssertionError("update_main_results loaded a report itself")

    monkeypatch.setattr(main_tab, "gather_organisms", counting)
    monkeypatch.setattr(main_tab, "load_kraken_data", forbidden)
    for sample in (None, "barcode01"):
        _dash(app, config, sample, None, None, None, store=_store(manager),
              cache={"total_reads": 1234})
    assert len(calls) == 2
    assert calls[0]["aggregate_total_reads"] == 1234
    source = inspect.getsource(main_tab.register_main_callbacks)
    body = source.split("def update_main_results(")[1].split("@app.callback")[0]
    assert "load_kraken_data" not in body
    assert "render_organisms(" in body


# --------------------------------------------------------------------------- #
# The background worker: an empty singleton and the snapshot Store
# --------------------------------------------------------------------------- #

def test_the_worker_path_renders_what_the_api_states(app, tree, wm,
                                                     monkeypatch):
    from nanometa_live.core.watchlist.snapshot import (
        watchlist_entries_snapshot)
    _results, config, manager = tree
    view = _api(config, "barcode01")
    snapshot = watchlist_entries_snapshot(config)
    store = _store(manager)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
    ranks, min_ab, top = FILTERS[1]
    out = _dash(app, config, "barcode01", ranks, min_ab, top, store=store,
                snapshot=snapshot)
    assert [_card_fields(c) for c in _dash_cards(app, out)] == \
        _api_cards(view, ranks, min_ab, top)


# --------------------------------------------------------------------------- #
# Corrections
# --------------------------------------------------------------------------- #

def _write_report(root, lines, name="barcode01"):
    kraken = root / "results" / "kraken2"
    kraken.mkdir(parents=True, exist_ok=True)
    (kraken / f"{name}.kraken2.report.txt").write_text(
        "".join("\t".join(str(x) for x in line) + "\n" for line in lines))
    backdate(root / "results")
    return root / "results"


def test_tied_rows_at_the_cut_are_in_report_order(app, wm, tmp_path):
    """Today's ``sort_values`` is not stable: which tied rows were shown,
    and in which order, was undefined. 40 species share 50 reads and the
    cut of 10 falls inside them."""
    lines = [("10.00", 400, 400, "U", 0, "unclassified"),
             ("90.00", 3600, 0, "R", 1, "root")]
    tied = [7000 + (i * 37) % 101 for i in range(40)]
    lines += [("1.25", 50, 50, "S", t, f"  Tied species {t}") for t in tied]
    results = _write_report(tmp_path, lines)
    out = _dash(app, {"main_dir": str(results)}, "barcode01", ["S"], 0, 10)
    assert [r["taxid"] for r in out[2]] == tied[:10]


def test_the_watched_badge_counts_the_detected_cards(app, wm, monkeypatch,
                                                     tmp_path):
    """A watched genus with reads is a detected card, and the banner (which
    lists species-rank hits) does not name it; the badge counted the banner
    and read 0/1 beside "Detected (1)"."""
    _install(monkeypatch, wm, (WatchedTaxon(263, "Francisella", 0),))
    results = _write_report(tmp_path, [
        ("10.00", 10, 10, "U", 0, "unclassified"),
        ("90.00", 90, 0, "R", 1, "root"),
        ("90.00", 90, 90, "G", 263, "  Francisella")])
    out = _dash(app, {"main_dir": str(results)}, "barcode01", None, None,
                None, store=[{"name": "Francisella", "taxid": 263}])
    assert "Detected (1)" in _all_text(out[7])
    assert out[8] == "1/1"


def test_a_grafted_watched_organism_shows_its_blast_result(app, wm,
                                                           monkeypatch,
                                                           tmp_path):
    """The store the callback received never carried ``db_taxid``, so the
    BLAST lookup of B. anthracis (NCBI 1392, database node 4005020) found
    nothing on the Organisms tab."""
    _install(monkeypatch, wm, (WatchedTaxon(
        4005020, "Bacillus anthracis", 0, ncbi_taxid=1392,
        threat_level="critical"),))
    results = _write_report(tmp_path, [
        ("0.00", 0, 0, "U", 0, "unclassified"),
        ("100.00", 100, 0, "R", 1, "root"),
        ("100.00", 100, 100, "S", 4005020, "  Bacillus_A anthracis")])
    write_blast_result(results, "barcode01", 4005020, 100, 90)
    backdate(results)
    config = {"main_dir": str(results), "blast_validation": True}
    out = _dash(app, config, "barcode01", None, None, None,
                store=[{"name": "Bacillus anthracis", "taxid": 1392}])
    (card,) = _dash_cards(app, out)
    assert _card_fields(card)[6] == ["BLAST Verified",
                                     "90% verified (90 of 100 reads)"]


def test_the_results_folder_is_the_one_the_verdict_reads(app, wm, tmp_path):
    """``results_output_directory`` names a folder that is gone and
    ``main_dir`` one that exists: the tab read the second, the verdict
    (``resolve_outdir_for_fingerprint``) the first."""
    results = write_results_tree(tmp_path, ["barcode01"], 20, 4, 2)
    config = {"results_output_directory": str(tmp_path / "gone"),
              "main_dir": str(results)}
    out = _dash(app, config, None, None, None, None)
    summary = _all_text(out[0])
    assert om.NO_DATA_TITLE in summary and om.NO_RESULTS_MESSAGE in summary
    assert out[2] == []


def test_a_fractional_show_top_reads_as_the_default(app, tree):
    """A browser does not send 10.5: dbc's Input sends null for any value
    that fails ``checkValidity`` (step, min or max). This pins that a direct
    call with such a value does not raise; ``.head(10.5)`` raised TypeError
    and the tab showed its error."""
    _results, config, manager = tree
    out = _dash(app, config, "barcode01", ["S"], 0, 10.5,
                store=_store(manager))
    assert out[3] == str(om.DEFAULT_TOP)
    assert "Error" not in _all_text(out[0])


def test_the_dash_controls_give_todays_rows(app, tree):
    """Every value the controls can send (the rank checklist's subsets, a
    Show Top of 5 to 100 or None, a Minimum Abundance of 0 to 100 or None)
    goes through ``normalise_organism_filters`` and selects today's rows,
    ties in report order."""
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    from tests.test_viewmodels_organisms import _todays_chain, _todays_inputs
    results, config, manager = tree
    frame = load_kraken_data(str(results), "barcode01")
    subsets = [list(c) for n in range(5)
               for c in itertools.combinations(om.ORGANISM_RANKS_OFFERED, n)]
    store = _store(manager)
    for raw in itertools.product(subsets, (None, 0, 0.1, 1),
                                 (None, 5, 10, 100)):
        out = _dash(app, config, "barcode01", *raw, store=store)
        expected = _todays_chain(frame, *_todays_inputs(*raw), kind="stable")
        assert [r["taxid"] for r in out[2]] == expected, (
            raw, _all_text(out[0])[:400])


def test_filter_controls_take_the_view_models_defaults_and_limits():
    from nanometa_live.app.layouts.main_layout import create_main_layout
    layout = create_main_layout()
    top = _find(layout, "top-organisms-count")
    minimum = _find(layout, "min-abundance")
    ranks = _find(layout, "tax-rank-filter")
    assert (top.value, top.min, top.max) == (om.DEFAULT_TOP, om.TOP_MIN,
                                             om.TOP_MAX)
    assert minimum.value == om.DEFAULT_MIN_ABUNDANCE
    assert ranks.value == list(om.DEFAULT_RANKS)
    assert [o["value"] for o in ranks.options] == list(
        om.ORGANISM_RANKS_OFFERED)
    source = Path(inspect.getsourcefile(create_main_layout)).read_text()
    for literal in ("value=10,", "value=0.1,", 'value=["S", "G"]'):
        assert literal not in source, literal


# --------------------------------------------------------------------------- #
# Unchanged on the tab
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("data,texts,colours", [
    ({"status": "validated", "validation_rate": 92.4, "validated_reads": 924,
      "total_reads": 1000},
     ["BLAST Verified", "92% verified (924 of 1,000 reads)"], ["success"]),
    ({"status": "partial", "validation_rate": 61.0, "validated_reads": 61,
      "total_reads": 100},
     ["Partial Match", "61% verified (61 of 100 reads)"], ["warning"]),
    ({"status": "failed", "validation_rate": 12.0, "validated_reads": 12,
      "total_reads": 100},
     ["Low Match", "12% verified (12 of 100 reads)"], ["danger"]),
    ({"status": "no_data"},
     ["Not Verified", "BLAST validation not available"], ["secondary"]),
    ({"status": "partial", "validation_rate": 64.0, "validated_reads": 64,
      "total_reads": 100, "minimap2_validated_reads": 88,
      "minimap2_validation_rate": 88.0, "minimap2_avg_mapq": 42.4,
      "minimap2_total_reads": 100, "minimap2_status": "validated"},
     ["BLAST", "64%", "64% (64/100)", "minimap2", "88%",
      "88% (88/100) MapQ:42"], ["warning", "warning", "info", "success"]),
])
def test_the_badges_dash_draws(data, texts, colours):
    """The card renders the view's badge records."""
    import dataclasses
    from nanometa_live.app.components.organism_components import (
        ValidationBadges)
    from nanometa_live.viewmodels.organism_validation import validation_badges
    drawn = ValidationBadges([dataclasses.asdict(b)
                              for b in validation_badges(data)])
    assert _strings(drawn) == texts
    assert [n.color for n in _walk(drawn)
            if isinstance(n, dbc.Badge)] == colours


def _validate_ids(component):
    return {n.id["taxid"] for n in _walk(component)
            if isinstance(getattr(n, "id", None), dict)
            and n.id.get("type") == "on-demand-validate"}


@pytest.mark.parametrize("enabled", [True, False])
def test_validate_is_offered_as_today(app, tree, enabled):
    """A non-watched species with at least ``min_reads_for_validation``
    reads offers Validate when BLAST validation is on; a genus never."""
    _results, config, manager = tree
    config = dict(config, blast_validation=enabled)
    view = _api(config, "barcode01")
    out = _dash(app, config, "barcode01", ["S", "G"], 0, 30,
                store=_store(manager))
    selected = _selected(view, ["S", "G"], 0, 30)
    shown = _validate_ids(out[1])
    store = _find(out[1], "organism-cards-overflow-data")
    if store is not None:
        toggle = get_callback_fn(app, "organism-cards-overflow",
                                 input_contains="show-more-organisms-btn")
        shown |= _validate_ids(toggle(1, False, store.data)[1])
    expected = {r.taxid for r in selected
                if enabled and not r.watched and r.rank == "S"
                and r.reads >= config["min_reads_for_validation"]}
    assert shown == expected
    assert any(r.rank == "G" for r in selected) and (shown or not enabled)


def test_a_render_failure_is_shown_as_the_error_state(app, tree, monkeypatch):
    """The view never raises; should building a component raise, the tab
    shows the error state with the exception's text (as today's try/except
    showed an error alert) and still returns its ten outputs."""
    from nanometa_live.app.tabs import organisms_render
    _results, config, manager = tree

    def boom(*_a, **_k):
        raise RuntimeError("a card could not be built")
    monkeypatch.setattr(organisms_render, "_organism_cards", boom)
    out = _dash(app, config, "barcode01", None, None, None,
                store=_store(manager))
    assert len(out) == 10
    summary = _all_text(out[0])
    assert om.ERROR_TITLE in summary
    assert "a card could not be built" in summary
    assert out[8] == f"0/{len(WATCHED)}"


def test_the_no_output_state_renders_its_own_words(wm):
    """``no_output`` (a sample without output) is new to the Dash tab's
    renderer: the tab could not tell it from a sample not yet measured. The
    renderer states the view's words, in the summary and in the cards area,
    where "Organism cards will appear here once analysis is complete"
    would promise a result that is not coming."""
    import pandas as pd
    from nanometa_live.app.tabs.organisms_render import render_organisms
    view = om.build_organisms_view(pd.DataFrame(), sample="barcode07",
                                   config={}, watchlist=(), has_output=False)
    assert view.state == "no_output"
    out = render_organisms(view, ranks=None, min_abundance=None, top=None)
    assert len(out) == 9
    summary = _all_text(out[0])
    assert view.title in summary and om.NO_OUTPUT_MESSAGE in summary
    assert _all_text(out[1]) == summary
    assert out[2] == [] and out[3] == out[4] == "0" and out[5] is None


# --------------------------------------------------------------------------- #
# Fix round 1
# --------------------------------------------------------------------------- #

def test_a_sample_without_output_reads_as_the_api_states(app, wm, tmp_path):
    """barcode03 is listed by the manifest as failed: the API states
    ``no_output``; Dash read "No report could be read for this sample
    yet." because it passed no ``has_output``. Both now decide it with
    ``_dataless_samples`` from the same lists."""
    from tests.test_api_organisms import _with_failed_sample
    results = _with_failed_sample(tmp_path / "c")
    config = {"main_dir": str(results)}
    available, mapping = _sample_stores(results)
    for sample, state in (("barcode03", "no_output"), ("barcode01", "ok")):
        view = _api(config, sample)
        assert view["state"] == state
        out = _dash(app, config, sample, None, None, None,
                    available=available, mapping=mapping)
        summary = _all_text(out[0])
        if state == "no_output":
            assert view["message"] == om.NO_OUTPUT_MESSAGE
            assert view["title"] in summary and view["message"] in summary
        else:
            assert out[3] != "0" and om.NO_OUTPUT_MESSAGE not in summary
    # The aggregate is never a sample without output.
    out = _dash(app, config, None, None, None, None, available=available,
                mapping=mapping)
    assert out[3] != "0"


def test_a_failing_view_shows_the_error_alert(app, tree, monkeypatch):
    """Should the view computation itself raise, the tab shows the danger
    Alert with the exception's text instead of keeping stale outputs."""
    _results, config, manager = tree

    def fail(**_kwargs):
        raise RuntimeError("the view could not be computed")
    monkeypatch.setattr(main_tab, "gather_organisms", fail)
    out = _dash(app, config, "barcode01", None, None, None,
                store=_store(manager))
    assert len(out) == 10
    for area in (out[0], out[1]):
        assert isinstance(area, dbc.Alert) and area.color == "danger"
        text = _all_text(area)
        assert om.ERROR_TITLE in text
        assert "the view could not be computed" in text
    assert out[2] == [] and out[6] == {"display": "none"}


# --------------------------------------------------------------------------- #
# Final fix wave: a sample with a report is shown whatever the manifest says
# --------------------------------------------------------------------------- #

def _manifest_failed(results, failed):
    canonical = results / "canonical"
    canonical.mkdir(exist_ok=True)
    (canonical / "_manifest.json").write_text(__import__("json").dumps({
        "samples": ["barcode01", "barcode02"], "failed_samples": failed}))
    backdate(results)


def test_a_manifest_failed_sample_with_a_report_shows_its_rows(app, tree):
    """barcode02 has a report and the manifest lists it as failed (it
    describes the previous run after a Continue). The tab shows its rows
    and watched cards, not "This sample has produced no output."."""
    results, config, manager = tree
    _manifest_failed(results, ["barcode02"])
    available, mapping = _sample_stores(results)
    out = _dash(app, config, "barcode02", None, None, None,
                store=_store(manager), available=available, mapping=mapping)
    view = _api(config, "barcode02")
    assert view["state"] == "ok"
    summary = _all_text(out[0])
    assert om.NO_OUTPUT_MESSAGE not in summary
    assert out[3] != "0" and out[2]
    assert out[6] != {"display": "none"}
    assert f"Detected ({view['watched_detected']})" in _all_text(out[7])
    assert out[8] == f"{view['watched_detected']}/{view['watched_total']}"
    assert view["watched_detected"] == 24


def test_a_sample_only_under_batch_reports_is_never_no_output(app, tree,
                                                              monkeypatch):
    """A barcode whose first data is ``kraken2/<sample>/batch_reports/``
    while the mapping Store still lacks it (the mapping cache keys on
    top-level folder times): the tab reads its report or says it is not yet
    measured, never that it produced no output."""
    from tests.organism_trees import kraken_report
    results, config, manager = tree
    available, mapping = _sample_stores(results)
    assert "barcode03" not in mapping and mapping
    batch = results / "kraken2" / "barcode03" / "batch_reports"
    batch.mkdir(parents=True)
    (batch / "batch_0.kraken2.report.txt").write_text(
        kraken_report(60, 8, 4, seed=5, watched=WATCHED[:3]))
    backdate(results)
    out = _dash(app, config, "barcode03", None, None, None,
                store=_store(manager), available=available, mapping=mapping)
    summary = _all_text(out[0])
    assert om.NO_OUTPUT_MESSAGE not in summary
    assert out[3] != "0"
    # The same, but left unread by the load (as a report inside its
    # stability window is; the load is replaced so the test does not depend
    # on the clock): the frame is empty, a report is on disk, so the sample
    # is not yet measured, not "no output".
    batch = results / "kraken2" / "barcode04" / "batch_reports"
    batch.mkdir(parents=True)
    (batch / "batch_0.kraken2.report.txt").write_text(
        kraken_report(60, 8, 4, seed=6, watched=WATCHED[:3]))
    import pandas as pd
    monkeypatch.setattr(om, "load_kraken_data",
                        lambda main_dir, sample: pd.DataFrame())
    out = _dash(app, config, "barcode04", None, None, None,
                store=_store(manager), available=available, mapping=mapping)
    summary = _all_text(out[0])
    assert om.NOT_MEASURED_MESSAGE in summary, summary


AWAITING = "Organism cards will appear here once analysis is complete"


def test_the_awaiting_sentence_only_where_a_result_can_come(wm):
    """The cards area says cards will appear only in the states where they
    can (no results folder yet, a report not yet read); beside ``no_output``
    and ``error`` it repeats the state's own words, as the error Alert
    already did."""
    import pandas as pd
    from nanometa_live.app.tabs.organisms_render import render_organisms
    render = dict(ranks=None, min_abundance=None, top=None)
    views = {
        "no_results": om.build_organisms_view(
            None, sample="barcode07", config={}, watchlist=()),
        "not_measured": om.build_organisms_view(
            pd.DataFrame(), sample="barcode07", config={}, watchlist=()),
        "no_output": om.build_organisms_view(
            pd.DataFrame(), sample="barcode07", config={}, watchlist=(),
            has_output=False),
        "error": om.error_organisms_view("barcode07", "disk gone"),
    }
    for state, view in views.items():
        assert view.state == state
        out = render_organisms(view, **render)
        cards = _all_text(out[1])
        if state in ("no_results", "not_measured"):
            assert AWAITING in cards, state
        else:
            assert AWAITING not in cards and "Awaiting Results" not in cards
            assert view.message in cards, state


def test_a_failing_view_without_a_message_names_its_type(app, tree,
                                                         monkeypatch):
    _results, config, manager = tree

    def fail(**_kwargs):
        raise RuntimeError()
    monkeypatch.setattr(main_tab, "gather_organisms", fail)
    out = _dash(app, config, "barcode01", None, None, None,
                store=_store(manager))
    assert "RuntimeError" in _all_text(out[0])
