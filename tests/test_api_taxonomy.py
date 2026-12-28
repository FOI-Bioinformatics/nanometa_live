"""GET /taxonomy and GET /samples/{sample}/taxonomy.

Each route reads one ``hub.snapshot()`` and hands its results folder and the
number of samples in its list to the view, so the epoch, the folder, the
sample list and the figure of one response agree. A sample name from the
URL is looked up in the hub's sample list before any loader; an unknown one
is HTTP 404 with a sentence. The settings arrive as text and are applied by
``normalise_taxonomy_settings``: a malformed or repeated parameter takes its
default and is never a 422. An unexpected failure, or a view the response
model refuses, is the view's error state, never a 500; nothing here runs in
a hub tick.
"""

import dataclasses
import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import get_args
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tests import qc_trees, taxonomy_trees
from tests.organism_trees import build_watchlist_manager

pytestmark = pytest.mark.unit

COMPLETED = {"running": False, "completed": True,
             "pipeline_status": "completed"}
VIEW_MODULE = "nanometa_live.viewmodels.taxonomy"


class Backend:
    def __init__(self):
        self.status = dict(COMPLETED)
        self.config = None

    def get_status(self):
        return dict(self.status)


def _build(main_dir=None, **config):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    boot = dict(config)
    if main_dir:
        boot["results_output_directory"] = str(main_dir)
    session = ConfigService(boot or None, backend=backend)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub)), hub


def _clear():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.watchlist import watchlist_manager as wm
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
    _clear()
    yield wm
    _clear()


def _install(monkeypatch, wm, entries):
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(entries))


def _small(tmp_path, name="small"):
    results = tmp_path / name / "results"
    entries = taxonomy_trees.small_tree(str(results))
    return str(results), entries


def _get(client, path, query=""):
    r = client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))
    assert r.status_code == 200, (path, query, r.status_code, r.text)
    return r.json()


def _expected(client, hub, sample, raw=None, *, has_output=True):
    """What a route must answer: the view model of ``gather_taxonomy`` on
    the snapshot's folder, with the applied settings and the number of
    samples in the hub's list."""
    from nanometa_live.api.models import TaxonomyViewModel
    from nanometa_live.viewmodels.taxonomy import (
        gather_taxonomy, normalise_taxonomy_settings)
    snap = hub.snapshot()
    config = client.app.state.config_service.effective_config(snap.status)
    settings = normalise_taxonomy_settings(
        raw or {}, config=config, n_samples=len(snap.samples),
        aggregate=sample is None)
    view = gather_taxonomy(config=config, sample=sample,
                           main_dir=snap.results_dir, settings=settings,
                           has_output=has_output,
                           n_samples=len(snap.samples))
    return TaxonomyViewModel.from_view(view).model_dump(mode="json")


# --------------------------------------------------------------------------- #
# The view states, through both routes
# --------------------------------------------------------------------------- #

def test_both_routes_are_the_views_of_gather_taxonomy(_isolated, monkeypatch,
                                                     tmp_path):
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, hub = _build(results)
    allv = _get(client, "/taxonomy")
    one = _get(client, "/samples/barcode01/taxonomy", "view=sunburst")
    snap = hub.snapshot()
    for body in (allv, one):
        assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
        assert body["view"]["state"] == "ok"
        assert body["view"]["figure"]["data"], body["view"]
    assert allv["view"] == _expected(client, hub, None)
    assert one["view"] == _expected(client, hub, "barcode01",
                                    {"view": "sunburst"})
    a, o = allv["view"], one["view"]
    assert (a["sample"], o["sample"]) == ("All Samples", "barcode01")
    assert a["figure"]["data"][0]["type"] == "sankey"
    assert o["figure"]["data"][0]["type"] == "sunburst"
    assert a["settings"] == {
        "view": "sankey", "preset": "standard",
        "levels": ["P", "C", "O", "F", "G", "S"],
        "domains": ["Bacteria", "Archaea", "Eukaryota", "Viruses"],
        "min_reads": 10, "max_taxa": 10, "color": "lineage",
        "height": "auto"}
    assert a["presets"]["standard"] == ["P", "C", "O", "F", "G", "S"]
    assert any(item["watched"] for item in a["legend"])


def test_filters_that_leave_nothing_are_ok_with_a_sentence(
        _isolated, tmp_path):
    from nanometa_live.viewmodels.taxonomy import STATE_OK
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    for path in ("/taxonomy", "/samples/barcode01/taxonomy"):
        v = _get(client, path, "min_reads=999999")["view"]
        assert (v["state"], v["figure"]) == (STATE_OK, None), path
        assert v["empty_text"] == "No data matches the selected filters"


def test_no_results_folder_is_a_state(_isolated):
    from nanometa_live.viewmodels import taxonomy as tx
    client, _hub = _build(None)
    v = _get(client, "/taxonomy")["view"]
    assert (v["state"], v["message"], v["figure"]) == (
        tx.STATE_NO_RESULTS, tx.NO_RESULTS_MESSAGE, None)


def test_a_sample_without_output_is_a_state(_isolated, tmp_path):
    """barcode02 is listed by the manifest as failed and has no report."""
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    qc_trees.write_manifest(results, ["barcode01", "barcode02"],
                            failed=["barcode02"])
    qc_trees.backdate(results)
    client, hub = _build(results)
    assert [s.has_output for s in hub.snapshot().samples
            if s.name == "barcode02"] == [False]
    v = _get(client, "/samples/barcode02/taxonomy")["view"]
    assert (v["state"], v["sample"], v["message"]) == (
        tx.STATE_NO_OUTPUT, "barcode02", tx.NO_OUTPUT_MESSAGE)


def test_nothing_loaded_is_not_measured_on_both_routes(_isolated, tmp_path):
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    with patch(f"{VIEW_MODULE}.load_kraken_data",
               return_value=pd.DataFrame()):
        allv = _get(client, "/taxonomy")["view"]
        one = _get(client, "/samples/barcode01/taxonomy")["view"]
    assert (allv["state"], allv["message"]) == (
        tx.STATE_NOT_MEASURED, tx.NOT_MEASURED_AGGREGATE_MESSAGE)
    assert (one["state"], one["message"]) == (
        tx.STATE_NOT_MEASURED, tx.NOT_MEASURED_MESSAGE)


def test_a_loader_failure_is_the_error_state_on_both_routes(_isolated,
                                                            tmp_path):
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    with patch(f"{VIEW_MODULE}.load_kraken_data",
               side_effect=RuntimeError("disk gone")):
        for path, sample in (("/taxonomy", "All Samples"),
                             ("/samples/barcode01/taxonomy", "barcode01")):
            v = _get(client, path)["view"]
            assert (v["state"], v["message"], v["sample"], v["figure"]) == (
                tx.STATE_ERROR, tx.ERROR_PREFIX + "disk gone", sample, None)


def test_an_unreadable_report_is_stated(_isolated, monkeypatch, tmp_path):
    from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause
    results = str(tmp_path / "unreadable" / "results")
    taxonomy_trees.unreadable_tree(results)
    client, _hub = _build(results)
    v = _get(client, "/taxonomy")["view"]
    assert v["state"] == "ok" and v["figure"] is not None
    assert unreadable_reports_clause(1) in v["notes"]


def test_an_unexpected_failure_is_the_error_state(_isolated, tmp_path):
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    with patch("nanometa_live.api.taxonomy.gather_taxonomy",
               side_effect=RuntimeError("boom")):
        for path, sample, agg in (
                ("/taxonomy", "All Samples", True),
                ("/samples/barcode01/taxonomy", "barcode01", False)):
            body = _get(client, path, "view=sunburst&max_taxa=50")
            assert body["results_dir"] == results
            v = body["view"]
            assert (v["state"], v["message"], v["sample"], v["figure"]) == (
                tx.STATE_ERROR, tx.ERROR_PREFIX + "boom", sample, None)
            # The settings the request asked for are still the applied ones.
            assert (v["settings"]["view"], v["settings"]["max_taxa"]) == (
                "sunburst", 50)
            assert v["min_reads_hint"] == tx.min_reads_default({}, 1, agg)[1]
        assert client.get(
            "/api/v1/samples/nope/taxonomy").status_code == 404


def test_the_view_gets_the_snapshots_folder_sample_count_and_has_output(
        _isolated, tmp_path):
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    qc_trees.write_manifest(results, ["barcode01", "barcode02", "barcode03"],
                            failed=["barcode03"])
    qc_trees.backdate(results)
    client, hub = _build(results)
    snap = hub.snapshot()
    assert len(snap.samples) == 3
    with patch("nanometa_live.api.taxonomy.gather_taxonomy",
               wraps=tx.gather_taxonomy) as spy:
        _get(client, "/taxonomy")
        _get(client, "/samples/barcode03/taxonomy")
    calls = [c.kwargs for c in spy.call_args_list]
    assert [(c["main_dir"], c["n_samples"], c["sample"], c["has_output"])
            for c in calls] == [(results, 3, None, True),
                                (results, 3, "barcode03", False)]


# --------------------------------------------------------------------------- #
# Settings from the query string
# --------------------------------------------------------------------------- #

#: Query strings a hand-edited or stale URL may carry, each with the
#: settings that must be applied (the defaults where not named).
MALFORMED = [
    ("view=pie&preset=nope&levels=X&domains=Mars&min_reads=-3&max_taxa=7"
     "&color=red&height=12", {}),
    ("min_reads=0", {}),
    ("min_reads=abc", {}),
    ("min_reads=99999999999999999999", {}),
    ("max_taxa=99999999999999999999&height=", {}),
    ("view=sunburst&view=sunburst", {}),        # a repeated scalar
    ("max_taxa=5&max_taxa=50", {}),
    ("preset=standard&levels=S1", {}),          # S1 not under this preset
    ("preset=custom&levels=G&levels=S1&levels=zz", {"preset": "custom",
                                                    "levels": ["G", "S1"]}),
    ("preset=custom&levels=S,P,,C", {"preset": "custom",
                                     "levels": ["P", "C", "S"]}),
    ("domains=Viruses&domains=Bacteria", {"domains": ["Bacteria",
                                                      "Viruses"]}),
    ("view=%ff%fe&%ff=1&levels=%00", {}),
    ("view=SANKEY&color=Lineage&preset=Standard", {}),
    ("unknown=1&view=sunburst", {"view": "sunburst"}),
    ("max_taxa=0&min_reads=3&height=2000&color=dark", {
        "max_taxa": 0, "min_reads": 3, "height": "2000", "color": "dark"}),
]


@pytest.mark.parametrize("query, applied", MALFORMED,
                         ids=[q for q, _ in MALFORMED])
def test_a_malformed_query_is_never_an_error(_isolated, tmp_path, query,
                                             applied):
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    defaults = {"view": "sankey", "preset": "standard",
                "levels": ["P", "C", "O", "F", "G", "S"],
                "domains": ["Bacteria", "Archaea", "Eukaryota", "Viruses"],
                "min_reads": 10, "max_taxa": 10, "color": "lineage",
                "height": "auto"}
    for path in ("/taxonomy", "/samples/barcode01/taxonomy"):
        r = client.get(f"/api/v1{path}?{query}")
        assert r.status_code == 200, (path, query, r.text)
        v = r.json()["view"]
        assert v["state"] == "ok", (path, query, v["message"])
        assert v["settings"] == {**defaults, **applied}, (path, query)


# --------------------------------------------------------------------------- #
# The sample gate, one snapshot per response, the tick
# --------------------------------------------------------------------------- #

_LOADERS = [
    "nanometa_live.api.taxonomy.gather_taxonomy",
    f"{VIEW_MODULE}._build_view",
    f"{VIEW_MODULE}.load_kraken_data",
    f"{VIEW_MODULE}.sample_has_report_file",
    f"{VIEW_MODULE}.build_sankey",
    f"{VIEW_MODULE}.build_sunburst",
]


def test_unknown_sample_is_404_and_calls_no_loader(_isolated, tmp_path):
    results, _entries = _small(tmp_path)
    # "elsewhere" is a barcode of an older results folder, not this one.
    other = str(tmp_path / "old" / "results")
    taxonomy_trees.small_tree(other, sample="elsewhere")
    client, _hub = _build(results)
    _get(client, "/taxonomy")  # the hub has ticked; its sample list is known
    # ".." is sent encoded: the client would resolve a bare one.
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples",
             "elsewhere", "BARCODE01", "barcode01%2F..%2Fbarcode02"]
    patches = [patch(n) for n in _LOADERS]
    mocks = [p.start() for p in patches]
    try:
        for name in names:
            r = client.get(f"/api/v1/samples/{name}/taxonomy?view=sunburst")
            assert r.status_code == 404, name
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/nope/taxonomy")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_one_snapshot_per_response(_isolated, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick:
    both routes answer with A's folder, epoch and figure, and a sample that
    exists only in B is 404."""
    a, _entries = _small(tmp_path, "a")
    b = str(tmp_path / "b" / "results")
    taxonomy_trees.gtdb_tree(b, sample="onlyb")
    client, _hub = _build(a)
    session = client.app.state.config_service
    paths = ["/taxonomy", "/samples/barcode01/taxonomy"]
    before = {p: _get(client, p) for p in paths}
    assert before["/taxonomy"]["results_dir"] == a
    session.adopt_launch({"results_output_directory": b})
    after = {p: _get(client, p) for p in paths}
    assert after == before
    for p in paths:
        assert after[p]["results_dir"] == a, p
    assert client.get("/api/v1/samples/onlyb/taxonomy").status_code == 404


def test_routes_add_nothing_to_the_tick(_isolated, monkeypatch, tmp_path):
    """A real tick over a tree with a watched organism calls none of the
    routes' builders. Recording mocks: the hub catches Exception, so a
    patch that raises could not fail this test."""
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    _client, hub = _build(results)
    names = [
        "nanometa_live.api.taxonomy.gather_taxonomy",
        "nanometa_live.api.taxonomy.normalise_taxonomy_settings",
        f"{VIEW_MODULE}.gather_taxonomy",
        f"{VIEW_MODULE}._build_view",
        f"{VIEW_MODULE}.watched_taxa",
        f"{VIEW_MODULE}.build_sankey",
        f"{VIEW_MODULE}.build_sunburst",
        f"{VIEW_MODULE}.load_kraken2_taxonomy",
    ]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        hub.tick()
        assert hub.snapshot().samples
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


def test_the_hub_module_does_not_import_the_taxonomy_routes():
    code = ("import sys, nanometa_live.api.hub; "
            "print('nanometa_live.api.taxonomy' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["False"]


def test_a_memo_hit_does_bounded_work(_isolated, monkeypatch, tmp_path):
    """After one request, the same request is a memo hit: no view build,
    no report parse, no figure build, no file opened."""
    from scripts.perf.instrument import count_syscalls
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.viewmodels import taxonomy as tx
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    path = "/samples/barcode01/taxonomy?view=sunburst&max_taxa=50"
    first = client.get(f"/api/v1{path}")
    assert first.status_code == 200
    assert loader_utils._freshness_epoch > 0  # the memo is in use
    with patch(f"{VIEW_MODULE}._build_view", wraps=tx._build_view) as build, \
            patch(f"{VIEW_MODULE}.build_sunburst",
                  wraps=tx.build_sunburst) as figure, \
            count_syscalls() as counted:
        second = client.get(f"/api/v1{path}")
    assert second.status_code == 200
    assert second.json() == first.json()
    assert (build.call_count, figure.call_count) == (0, 0)
    counts = counted.as_dict()
    assert counts["pandas.read_csv"] == 0, counts
    assert counts["builtins.open"] == 0, counts


def test_a_view_that_cannot_be_serialised_is_the_error_state(_isolated,
                                                            tmp_path):
    """A view the response model refuses (a state outside the literal, a
    figure that is not a JSON object) is answered with the error state and
    ``SERIALISE_FAILED``, the applied settings kept, never a 500."""
    from nanometa_live.api.taxonomy import SERIALISE_FAILED
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    good = tx.gather_taxonomy(
        config={}, sample=None, main_dir=results,
        settings=tx.normalise_taxonomy_settings({}, config={}, n_samples=1,
                                                aggregate=True))
    for weird in (dataclasses.replace(good, state="weird"),
                  dataclasses.replace(good, figure=["not", "an", "object"])):
        with patch("nanometa_live.api.taxonomy.gather_taxonomy",
                   return_value=weird):
            for path, sample in (("/taxonomy", "All Samples"),
                                 ("/samples/barcode01/taxonomy",
                                  "barcode01")):
                v = _get(client, path, "view=sunburst")["view"]
                assert (v["state"], v["message"], v["sample"],
                        v["figure"]) == (
                    tx.STATE_ERROR, tx.ERROR_PREFIX + SERIALISE_FAILED,
                    sample, None), path
                assert v["settings"]["view"] == "sunburst"


def test_the_same_failure_is_logged_once(_isolated, tmp_path, caplog):
    """Three requests that fail the same way give one WARNING, whether the
    route caught the failure or the view did (the view logs its error state
    itself, so the route does not log it again); a new message gives a
    second one."""
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    cases = (("nanometa_live.api.taxonomy.gather_taxonomy", "route"),
             (f"{VIEW_MODULE}.load_kraken_data", "loader"))
    for target, where in cases:
        for message in ("first", "second"):
            text = f"{message} {where} failure"
            caplog.clear()
            with patch(target, side_effect=RuntimeError(text)), \
                    caplog.at_level("WARNING", logger="nanometa_live"):
                for _ in range(3):
                    r = client.get("/api/v1/taxonomy")
                    assert r.status_code == 200
                    assert r.json()["view"]["state"] == "error"
            warnings = [x for x in caplog.records
                        if x.levelname == "WARNING" and text in x.getMessage()]
            assert len(warnings) == 1, (target, message,
                                        [x.getMessage() for x in caplog.records])


# --------------------------------------------------------------------------- #
# The models
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("dc_name, model_name", [
    ("TaxonomyView", "TaxonomyViewModel"),
    ("TaxonomySettings", "TaxonomySettingsView"),
    ("LegendItem", "TaxonomyLegendItemView")])
def test_models_carry_exactly_the_dataclass_fields(dc_name, model_name):
    from nanometa_live.api import models
    vm = importlib.import_module(VIEW_MODULE)
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    assert dc_fields == set(getattr(models, model_name).model_fields)


def test_the_literals_are_the_view_models_choices():
    from nanometa_live.api import models
    from nanometa_live.viewmodels import taxonomy as tx
    assert get_args(models.TaxonomyChart) == tx.VIEWS
    assert get_args(models.TaxonomyPreset) == tx.PRESET_CHOICES
    assert get_args(models.TaxonomyLevel) == tx.CHART_LEVEL_ORDER
    assert get_args(models.TaxonomyDomain) == tx.DOMAINS
    assert get_args(models.TaxonomyMaxTaxa) == tx.MAX_TAXA_CHOICES
    assert get_args(models.TaxonomyColor) == tx.COLOR_CHOICES
    assert get_args(models.TaxonomyHeight) == tx.HEIGHT_CHOICES
    assert set(get_args(models.TaxonomyState)) == {
        tx.STATE_OK, tx.STATE_NO_RESULTS, tx.STATE_NO_OUTPUT,
        tx.STATE_NOT_MEASURED, tx.STATE_ERROR}


def test_the_query_parameters_are_documented_as_text():
    """Each setting is a documented optional string parameter of both
    routes, so a client may send any text and no value is refused."""
    from nanometa_live.api.app import create_api
    from unittest.mock import MagicMock
    schema = create_api(MagicMock(), MagicMock(), MagicMock()).openapi()
    names = {"view", "preset", "levels", "domains", "min_reads", "max_taxa",
             "color", "height"}
    for path in ("/api/v1/taxonomy", "/api/v1/samples/{sample}/taxonomy"):
        params = {p["name"]: p for p in schema["paths"][path]["get"][
            "parameters"] if p["in"] == "query"}
        assert set(params) == names, path
        for p in params.values():
            assert p["required"] is False
            assert {"type": "string"} in p["schema"]["anyOf"], p


# --------------------------------------------------------------------------- #
# At scale: 96 barcodes of 3,100 species, 129 of them watched
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def scale(tmp_path_factory):
    return taxonomy_trees.scale_tree(tmp_path_factory.mktemp("tax96"))


def _scale_client(scale, monkeypatch, wm):
    _install(monkeypatch, wm, scale.entries)
    client, hub = _build(str(scale.results))
    assert len(hub.snapshot().samples) == 96
    return client


#: Payload budgets of ``GET /taxonomy`` at 96 samples, by query: the plan 3d
#: working budgets, the default one set by the controller's ruling T5-a for
#: this tree, where all 129 watched species are present.
BUDGETS = {"": 128_000, "max_taxa=50": 256_000}
#: The default settings' budget on the same tree with no watchlist: what the
#: cap alone allows.
UNWATCHED_DEFAULT_BUDGET = 64_000


def _sizes(client, queries):
    sizes, views = {}, {}
    for query in queries:
        r = client.get("/api/v1/taxonomy" + (f"?{query}" if query else ""))
        assert r.status_code == 200, query
        sizes[query], views[query] = len(r.content), r.json()["view"]
        assert views[query]["state"] == "ok", (query, views[query]["message"])
        assert views[query]["figure"] is not None, query
    return sizes, views


def test_payload_budgets_at_96(_isolated, monkeypatch, scale):
    client = _scale_client(scale, monkeypatch, _isolated)
    sizes, views = _sizes(client, ["max_taxa=50", ""])
    print(f"\nGET /taxonomy at 96 samples (bytes, nodes): "
          f"{ {q or 'defaults': (sizes[q], views[q]['node_count']) for q in sizes} }")
    assert sizes["max_taxa=50"] <= BUDGETS["max_taxa=50"], sizes
    assert views[""]["settings"]["max_taxa"] == 10


def test_the_default_payload_is_within_128_kb_at_96(_isolated, monkeypatch,
                                                    scale):
    """At the default settings the response was measured at 102,736 bytes and
    558 Sankey nodes on this tree (2026-11-30). Each watched species keeps its
    lineage whatever the cap and the minimum reads (a safety rule), and the
    129 watched species, spread over 3,100, keep most of the tree's upper
    ranks; with no watchlist the same request draws 57 nodes in about 12 kB.
    The budget is 128 kB here (ruling T5-a); the cap's own effect is pinned by
    ``test_the_default_payload_without_a_watchlist_is_within_64_kb_at_96``."""
    client = _scale_client(scale, monkeypatch, _isolated)
    sizes, views = _sizes(client, [""])
    print(f"\ndefaults, 129 watched: {sizes['']} bytes, "
          f"{views['']['node_count']} nodes")
    assert sizes[""] <= BUDGETS[""], sizes


def test_the_default_payload_without_a_watchlist_is_within_64_kb_at_96(
        _isolated, scale):
    """The same tree and request with nothing watched: only the cap of 10
    taxa per level applies (57 nodes, about 12 kB when measured)."""
    client, hub = _build(str(scale.results))
    assert len(hub.snapshot().samples) == 96
    sizes, views = _sizes(client, [""])
    print(f"\ndefaults, no watchlist: {sizes['']} bytes, "
          f"{views['']['node_count']} nodes")
    assert not any(item["watched"] for item in views[""]["legend"])
    assert sizes[""] <= UNWATCHED_DEFAULT_BUDGET, sizes


@pytest.mark.parametrize("chart", ["sankey", "sunburst"])
def test_uncapped_figure_at_3100_taxa_is_served(_isolated, monkeypatch,
                                                scale, chart):
    """Review Focus 4: "All" at 3,100 species is a figure, not an error."""
    client = _scale_client(scale, monkeypatch, _isolated)
    sizes, views = _sizes(client, [f"view={chart}&max_taxa=0"])
    (query, size), = sizes.items()
    view = views[query]
    assert view["settings"]["max_taxa"] == 0
    assert view["node_count"] >= taxonomy_trees.SCALE_SPECIES
    print(f"\nuncapped {chart} at 96 samples: {size} bytes, "
          f"{view['node_count']} nodes")


# --------------------------------------------------------------------------- #
# The fixtures
# --------------------------------------------------------------------------- #

def test_the_taxonomy_fixtures_hold_what_the_brief_names():
    from nanometa_live.api import models
    root = Path(__file__).resolve().parent / "fixtures" / "api"
    tax = {p.stem.split(".", 1)[1]: json.loads(p.read_text())
           for p in root.glob("taxonomy.*.json")}
    assert {"sankey", "sunburst", "watched", "rank_colours",
            "filtered_to_nothing", "not_measured", "no_output",
            "no_results", "error", "unreadable_report"} <= set(tax)
    assert {b["view"]["state"] for b in tax.values()} == set(
        get_args(models.TaxonomyState))
    assert tax["sankey"]["view"]["figure"]["data"][0]["type"] == "sankey"
    assert tax["sunburst"]["view"]["figure"]["data"][0]["type"] == "sunburst"
    assert any(i["watched"] for i in tax["watched"]["view"]["legend"])
    assert tax["rank_colours"]["view"]["settings"]["color"] != "lineage"
    nothing = tax["filtered_to_nothing"]["view"]
    assert (nothing["state"], nothing["figure"]) == ("ok", None)
    assert nothing["empty_text"]
    assert tax["unreadable_report"]["view"]["notes"]


@pytest.mark.parametrize("configured", [float("inf"), 1e308])
def test_an_unrepresentable_configured_floor_is_never_a_500(_isolated, tmp_path,
                                                           configured):
    """``default_reads_per_level: .inf`` raised OverflowError in the
    minimum-reads default, before the route's try (Task 5 review)."""
    results, _entries = _small(tmp_path)
    client, _hub = _build(results, default_reads_per_level=configured)
    for path in ("/taxonomy", "/samples/barcode01/taxonomy"):
        r = client.get(f"/api/v1{path}")
        assert r.status_code == 200, (path, r.text)
        assert r.json()["view"]["state"] == "ok"


def test_a_configuration_failure_is_the_error_state(_isolated, tmp_path):
    """A failure to read the session's configuration, or to apply the
    settings with it, is the view's error state with the default settings,
    as on the QC routes; it used to be a 500."""
    from nanometa_live.api import taxonomy as route
    from nanometa_live.viewmodels import taxonomy as tx
    results, _entries = _small(tmp_path)
    real_normalise, real_default = (route.normalise_taxonomy_settings,
                                    route.min_reads_default)

    def normalise(raw, **kw):
        if raw:  # the request's settings; the defaults are read without them
            raise RuntimeError("normaliser broke")
        return real_normalise(raw, **kw)

    def default(config, *args):
        if config is not None:
            raise OverflowError("too large")
        return real_default(config, *args)

    failures = (
        # The hub reads the configuration too, so the sample route would be
        # a 404 here; the aggregate route has no sample to look up.
        ("/taxonomy", "All Samples", "config gone", "sankey",
         lambda c: patch.object(c.app.state.config_service, "effective_config",
                                side_effect=RuntimeError("config gone"))),
        ("/samples/barcode01/taxonomy", "barcode01", "normaliser broke", "sankey",
         lambda c: patch.object(route, "normalise_taxonomy_settings", normalise)),
        # The settings were applied before the hint failed; they stand.
        ("/taxonomy", "All Samples", "too large", "sunburst",
         lambda c: patch.object(route, "min_reads_default", default)),
    )
    for path, sample, message, drawn, failure in failures:
        client, _hub = _build(results)
        with failure(client):
            r = client.get(f"/api/v1{path}", params={"view": "sunburst"})
        assert r.status_code == 200, (path, r.text)
        v = r.json()["view"]
        assert (v["state"], v["message"], v["sample"]) == (
            tx.STATE_ERROR, tx.ERROR_PREFIX + message, sample), path
        assert v["settings"]["view"] == drawn, path
