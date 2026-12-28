"""The Taxonomy view (``viewmodels/taxonomy.py``, ``gather_taxonomy``).

The view loads one selection's report, builds the Sankey or Sunburst with the
applied settings and sends the figure without its title and annotations; the
caption, legend and notes travel as data. Dash draws them back into the
figure (``taxonomy_render.decorate_figure``), which must give exactly the
figures Dash drew before the view existed (``tests/fixtures/taxonomy_oracle``,
recorded first). Corrections C1 to C5 of plan 3d are pinned here, with the
two review-focus cases (a grafted watched organism on a flextaxd/GTDB
database; a Kraken2 database that is unset, moved or has no inspect.txt).
"""
import json
import logging
import os
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import plotly.io as pio
import pytest

from nanometa_live.app.tabs.classification_helpers import WATCHED_COLOR
from nanometa_live.app.tabs.taxonomy_render import decorate_figure
from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import taxonomy as tx
from tests.organism_trees import build_watchlist_manager
from tests.taxonomy_trees import (
    TREES,
    config_for,
    report_text,
    small_taxonomy,
    unclassified_tree,
    write_report,
)

pytestmark = pytest.mark.unit

ORACLE = Path(__file__).parent / "fixtures" / "taxonomy_oracle"
NO_PROFILE = None


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    clear_all_loader_caches()
    tx.clear_taxonomy_memo()
    yield
    tx.clear_taxonomy_memo()
    clear_all_loader_caches()


def _install(monkeypatch, entries):
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(entries))


def _settings(**raw):
    raw.setdefault("min_reads", "10")
    return tx.normalise_taxonomy_settings(
        {k: str(v) for k, v in raw.items()}, config={}, n_samples=1,
        aggregate=False)


def _view(results, sample="barcode01", *, config=None, has_output=True, **raw):
    return tx.gather_taxonomy(
        config=config if config is not None else config_for(results),
        sample=sample, main_dir=str(results), settings=_settings(**raw),
        has_output=has_output, profile=NO_PROFILE)


def _json(fig):
    return json.loads(pio.to_json(fig, engine="json"))


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name, (writer, sample) in TREES.items():
        results = tmp_path_factory.mktemp(f"tax_{name}") / "results"
        built[name] = (results, writer(results), sample)
    return built


# --------------------------------------------------------------------------- #
# The oracle: Dash's figures, recorded before the builders changed
# --------------------------------------------------------------------------- #

def rounded(value, digits=12):
    """``value`` with every float rounded to ``digits`` significant digits.
    The Sankey's node positions are sums of floats whose last digit differs
    between numpy builds (the CI job on Python 3.11 against this machine,
    2026-12-14); the oracle states the drawing, not the rounding."""
    if isinstance(value, float):
        return float(f"{value:.{digits}g}")
    if isinstance(value, dict):
        return {k: rounded(v, digits) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v, digits) for v in value]
    return value


def _oracle_cases():
    for name in TREES:
        for case in json.loads((ORACLE / f"{name}.json").read_text()):
            yield name, case


@pytest.mark.parametrize("tree,case", list(_oracle_cases()))
def test_decorated_figure_equals_the_oracle(trees, monkeypatch, tree, case):
    results, entries, sample = trees[tree]
    _install(monkeypatch, entries)
    view, preset, cap, colour = case.split("|")
    got = _view(results, sample, view=view, preset=preset, max_taxa=cap, color=colour)
    assert got.state == "ok"
    expected = json.loads((ORACLE / f"{tree}.json").read_text())[case]
    assert rounded(_json(decorate_figure(got))) == rounded(expected)


def test_the_api_figure_has_no_title_or_annotations(trees, monkeypatch):
    results, entries, sample = trees["gtdb"]
    _install(monkeypatch, entries)
    for view in ("sankey", "sunburst"):
        got = _view(results, sample, view=view)
        layout = got.figure["layout"]
        assert "title" not in layout and "annotations" not in layout
        assert isinstance(got.figure, dict)
        json.dumps(got.figure)  # a JSON object
        assert got.caption.startswith("1,364 reads")
        assert "<" not in got.caption and got.legend_title
    sankey = _view(results, sample, view="sankey").figure["data"][0]
    # Ruling T2-a: the labels take layout.font.color, which React sets.
    assert "color" not in sankey.get("textfont", {})


# --------------------------------------------------------------------------- #
# C1 to C4: each cause of an empty or partial chart is stated
# --------------------------------------------------------------------------- #

def test_each_empty_cause_is_its_own_state(tmp_path, monkeypatch):
    _install(monkeypatch, [])
    # No results folder.
    missing = _view(tmp_path / "nowhere")
    # A sample with no output: the folder exists, its report does not.
    empty = tmp_path / "empty"
    os.makedirs(empty / "kraken2")
    no_output = _view(empty, has_output=False)
    # A report on disk that is not yet readable (inside its stability window).
    fresh = tmp_path / "fresh"
    write_report(fresh, "barcode01", report_text(*small_taxonomy()))
    not_measured = _view(fresh, has_output=False)
    # A sample whose reads are all unclassified.
    uncl = tmp_path / "uncl"
    unclassified_tree(uncl)
    unclassified = _view(uncl)

    assert [v.state for v in (missing, no_output, not_measured, unclassified)] == [
        "no_results", "no_output", "not_measured", "ok"]
    assert unclassified.figure is None
    words = [missing.message, no_output.message, not_measured.message,
             unclassified.empty_text]
    assert all(words) and len(set(words)) == 4
    assert "500" in unclassified.empty_text
    for v in (missing, no_output, not_measured):
        assert v.figure is None and v.empty_text is None


def test_filters_that_leave_nothing_are_stated(trees, monkeypatch):
    results, entries, sample = trees["small"]
    _install(monkeypatch, [])
    got = _view(results, sample, min_reads="999999", view="sunburst")
    assert (got.state, got.figure, got.empty_text) == (
        "ok", None, "No data matches the selected filters")


def test_an_unreadable_report_is_stated(trees, monkeypatch):
    results, entries, sample = trees["unreadable"]
    _install(monkeypatch, entries)
    got = _view(results, sample)
    assert got.state == "ok" and got.figure is not None
    assert unreadable_reports_clause(1) in got.notes


def test_a_builder_failure_is_the_error_state_logged_once(trees, monkeypatch, caplog):
    results, entries, sample = trees["small"]
    _install(monkeypatch, [])
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)

    def fail(*args, **kwargs):
        raise RuntimeError("the builder broke")

    monkeypatch.setattr(tx, "build_sankey", fail)
    with caplog.at_level(logging.DEBUG, logger=tx.logger.name):
        views = [_view(results, sample) for _ in range(3)]
    assert {v.state for v in views} == {"error"}
    assert all("the builder broke" in v.message for v in views)
    assert all(v.figure is None for v in views)
    warned = [r for r in caplog.records
              if r.levelno >= logging.WARNING and "the builder broke" in r.getMessage()]
    assert len(warned) == 1
    assert not tx._view_memo  # an error is not kept


def test_a_watched_lookup_failure_is_stated(trees, monkeypatch):
    results, entries, sample = trees["gtdb"]
    _install(monkeypatch, entries)

    def fail(frame, *, profile=None):
        raise KeyError("db_taxid")

    monkeypatch.setattr(tx, "watched_taxa", fail)
    got = _view(results, sample)
    assert got.state == "ok" and got.figure is not None
    (note,) = [n for n in got.notes if "atched" in n]
    assert "db_taxid" in note
    # The consequence the note warns of: the grafted organism, below the
    # floor, is not on the chart.
    names = [cd[3] for cd in got.figure["data"][0]["node"]["customdata"]]
    assert "Bacillus_A anthracis" not in names


# --------------------------------------------------------------------------- #
# C5 and review focus 1: watched labels and the grafted organism
# --------------------------------------------------------------------------- #

def _frame(rows):
    base = [(0.0, 0, 0, "U", 0, "unclassified"), (100.0, 40, 0, "R", 1, "root")]
    return pd.DataFrame(base + rows,
                        columns=["%", "cumul_reads", "reads", "rank", "taxid", "name"])


def test_a_row_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database(monkeypatch):
    _install(monkeypatch, [
        {"name": "Francisella tularensis", "taxid": 263, "threat_level": "critical",
         "enabled": True},
        {"name": "Bacillus subtilis", "taxid": 1423, "threat_level": "low",
         "enabled": True},
        {"name": "Candida auris", "taxid": 498019, "threat_level": "high",
         "enabled": True},
    ])
    # A database whose taxids are not NCBI's: report node 263 is a Bacillus
    # subtilis node, not F. tularensis.
    frame = _frame([(50.0, 20, 20, "S", 263, "  Bacillus subtilis")])
    gtdb = {"taxids_are_ncbi": False, "generates_gtdb_variants": True}
    assert tx.watched_taxa(frame, profile=gtdb) == {263: "Bacillus subtilis (low)"}
    # On an NCBI database the report taxid is the entry's, whatever the name.
    ncbi = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}
    frame = _frame([(50.0, 20, 20, "S", 498019, "  Candidozyma auris")])
    assert tx.watched_taxa(frame, profile=ncbi) == {498019: "Candida auris (high)"}


def test_a_grafted_watched_organism_is_kept_and_labelled(trees, monkeypatch):
    results, entries, sample = trees["gtdb"]
    _install(monkeypatch, entries)
    sankey = _view(results, sample, view="sankey")
    node = sankey.figure["data"][0]["node"]
    names = [cd[3] for cd in node["customdata"]]
    i = names.index("Bacillus_A anthracis")
    assert node["color"][i] == WATCHED_COLOR
    assert "Bacillus anthracis (critical)" in node["customdata"][i][5]
    assert "Bacillus_A" in names  # with its lineage
    assert any(item.watched for item in sankey.legend)

    sunburst = _view(results, sample, view="sunburst").figure["data"][0]
    j = next(k for k, lab in enumerate(sunburst["labels"]) if "Bacillus_A anthracis" in lab)
    assert sunburst["marker"]["line"]["color"][j] == WATCHED_COLOR
    assert "Bacillus anthracis (critical)" in sunburst["customdata"][j][3]
    assert any(p.endswith("Bacillus_A") for p in sunburst["parents"][j:j + 1])


SUBSPECIES = "Francisella tularensis subsp. holarctica"
SUBSPECIES_WATCHLIST = [{"name": SUBSPECIES, "taxid": 119857, "threat_level": "high",
                         "enabled": True}]


def test_a_watched_subspecies_reaches_the_chart(trees, monkeypatch):
    """TAX-17: species includes subspecies (``SPECIES_RANKS``). A watchlist
    entry for a subspecies (S1, 18 reads in the small tree) is identified on
    the chart's rows; where the subspecies level is drawn (Subspecies Focus)
    its node is kept under a minimum above its reads and marked, with its
    species and genus, on both charts. Under the default levels, which stop
    at species, its reads are in its species node (20 of them), which is not
    marked (ruling T8-a)."""
    results, _entries, sample = trees["small"]
    _install(monkeypatch, SUBSPECIES_WATCHLIST)
    label = f"{SUBSPECIES} (high)"

    sankey = _view(results, sample, view="sankey", preset="subspecies_focus", min_reads="50")
    assert sankey.state == "ok" and sankey.settings.levels == ("G", "S", "S1")
    node = sankey.figure["data"][0]["node"]
    names = [cd[3] for cd in node["customdata"]]
    i = names.index(SUBSPECIES)
    assert node["color"][i] == WATCHED_COLOR
    assert label in node["customdata"][i][5]
    assert {"Francisella", "Francisella tularensis"} <= set(names)     # with its lineage
    assert any(item.watched for item in sankey.legend)

    sunburst = _view(results, sample, view="sunburst", preset="subspecies_focus",
                     min_reads="50").figure["data"][0]
    j = next(k for k, lab in enumerate(sunburst["labels"]) if SUBSPECIES in lab)
    assert sunburst["marker"]["line"]["color"][j] == WATCHED_COLOR
    assert label in sunburst["customdata"][j][3]

    default = _view(results, sample, view="sankey")
    standard = default.figure["data"][0]["node"]
    rows = {cd[3]: cd for cd in standard["customdata"]}
    assert SUBSPECIES not in rows
    assert rows["Francisella tularensis"][0] == 20
    # Ruling T8-a (owner question 5): the species node that carries the
    # subspecies' reads is not marked, and the legend names no watched item.
    assert WATCHED_COLOR not in standard["color"]
    assert not any(item.watched for item in default.legend)


# --------------------------------------------------------------------------- #
# Review focus 2: no usable Kraken2 database
# --------------------------------------------------------------------------- #

def test_a_missing_database_draws_from_the_reports_parents(trees, monkeypatch, tmp_path,
                                                           caplog):
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    bare = tmp_path / "db_without_inspect"
    os.makedirs(bare)
    figures = []
    with caplog.at_level(logging.DEBUG):
        for db in ("", str(tmp_path / "moved_away"), str(bare)):
            for _ in range(2):
                got = _view(results, sample, config=config_for(results, kraken_db=db))
                assert got.state == "ok" and not got.notes
                figures.append(got.figure)
    assert all(f == figures[0] for f in figures)
    loud = [r for r in caplog.records if r.levelno > logging.DEBUG
            and r.name.startswith(("nanometa_live", "root"))]
    assert not loud, [r.getMessage() for r in loud]


# --------------------------------------------------------------------------- #
# The memo
# --------------------------------------------------------------------------- #

@pytest.fixture
def epoch(monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    return loader_utils


def _counted(results, sample="barcode01", **raw):
    with patch.object(tx, "_build_view", wraps=tx._build_view) as build:
        view = _view(results, sample, **raw)
    return view, build.call_count


def test_one_build_per_key(trees, monkeypatch, epoch):
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    first, built = _counted(results, sample)
    assert built == 1
    again, built = _counted(results, sample)
    assert (again is first, built) == (True, 0)
    assert _counted(results, sample, view="sunburst")[1] == 1
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    assert _counted(results, sample)[1] == 1
    # Epoch 0: the freshness check never ran here; the memo is bypassed.
    monkeypatch.setattr(epoch, "_freshness_epoch", 0)
    assert [_counted(results, sample)[1] for _ in range(2)] == [1, 1]


def test_a_watchlist_change_rebuilds(trees, monkeypatch, epoch):
    results, entries, sample = trees["gtdb"]
    _install(monkeypatch, entries)
    watched, built = _counted(results, sample)
    assert built == 1
    _install(monkeypatch, [])
    unwatched, built = _counted(results, sample)
    assert built == 1
    names = [cd[3] for cd in unwatched.figure["data"][0]["node"]["customdata"]]
    assert "Bacillus_A anthracis" not in names
    assert watched.figure != unwatched.figure


def test_at_most_32_entries(trees, monkeypatch, epoch):
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    first = _view(results, sample, min_reads="1")
    for n in range(2, 33):
        _view(results, sample, min_reads=str(n))
    assert _view(results, sample, min_reads="1") is first  # touched: most recent
    for n in range(33, 41):
        _view(results, sample, min_reads=str(n))
    assert len(tx._view_memo) == 32
    assert _counted(results, sample, min_reads="1")[1] == 0
    assert _counted(results, sample, min_reads="2")[1] == 1  # least recently used


def test_concurrent_first_readers_build_once(trees, monkeypatch, epoch):
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    built = []
    real = tx._build_view

    def build(*args, **kwargs):
        built.append(1)
        time.sleep(0.2)   # the other readers arrive while this one builds
        return real(*args, **kwargs)

    monkeypatch.setattr(tx, "_build_view", build)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(_view(results, sample))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(v is out[0] for v in out)


def test_a_hit_does_not_wait_behind_another_keys_build(trees, monkeypatch, epoch):
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    first = _view(results, sample)
    entered, release = threading.Event(), threading.Event()
    real = tx._build_view

    def build(*args, **kwargs):
        entered.set()
        release.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(tx, "_build_view", build)
    builder = threading.Thread(target=lambda: _view(results, sample, view="sunburst"))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(_view(results, sample)))
    try:
        assert entered.wait(5)
        reader.start()
        reader.join(2)
        assert not reader.is_alive(), "the hit waited behind another key's build"
        assert out[0] is first
    finally:
        release.set()
        builder.join()
        if reader.ident is not None:
            reader.join()


def test_memo_is_reset_by_both_paths(trees, monkeypatch, epoch):
    from scripts.perf import instrument
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _view(results, sample)
        assert tx._view_memo
        reset()
        assert not tx._view_memo, reset


# --------------------------------------------------------------------------- #
# Fix round 1
# --------------------------------------------------------------------------- #

def test_a_mapping_change_in_one_epoch_rebuilds(trees, monkeypatch, epoch):
    """The watched set follows the taxid mappings: a mapping loaded or
    extended after the first build moves no results file and no epoch."""
    from nanometa_live.core.taxonomy.taxid_mapping import (
        MappingConfidence, TaxidMapping, TaxidMappingCollection)
    results, _entries, sample = trees["gtdb"]
    # A name no report row carries: only a mapping can tie node 4005020 to it.
    _install(monkeypatch, [{"name": "Anthrax agent", "taxid": 1392,
                            "threat_level": "critical", "enabled": True}])
    collection = TaxidMappingCollection(database_path="/tmp/db")
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)

    def names(view):
        return [cd[3] for cd in view.figure["data"][0]["node"]["customdata"]]

    before, built = _counted(results, sample)
    assert built == 1 and "Bacillus_A anthracis" not in names(before)
    collection.mappings[1392] = TaxidMapping(
        ncbi_taxid=1392, canonical_name="Bacillus anthracis", db_taxid=4005020,
        confidence=MappingConfidence.EXACT, match_score=0.95)
    after, built = _counted(results, sample)
    assert built == 1
    assert "Bacillus_A anthracis" in names(after)


@pytest.mark.parametrize("aggregate", [False, True], ids=["one_sample", "all_samples"])
@pytest.mark.parametrize("unreadable", [False, True], ids=["not_yet", "unreadable"])
def test_not_measured_is_worded_by_its_cause(tmp_path, monkeypatch, aggregate, unreadable):
    _install(monkeypatch, [])
    results = tmp_path / "results"
    if unreadable:
        from tests.taxonomy_trees import MALFORMED_REPORT, backdate
        write_report(results, "barcode01", MALFORMED_REPORT)
        write_report(results, "barcode02", MALFORMED_REPORT)
        backdate(results)
    else:  # inside the stability window: not readable yet
        write_report(results, "barcode01", report_text(*small_taxonomy()))
    got = _view(results, "All Samples" if aggregate else "barcode01")
    assert got.state == "not_measured"
    expected = {
        (False, False): "No report could be read for this sample yet.",
        (True, False): "No report could be read yet.",
        (False, True): "No report of this sample could be read: 1 report is unreadable.",
        (True, True): "No report could be read: 2 reports are unreadable.",
    }[(aggregate, unreadable)]
    assert got.message == expected


# --------------------------------------------------------------------------- #
# Final review fix wave (S1, S2, S3, S4, ruling T8-a)
# --------------------------------------------------------------------------- #

def _names(view):
    return [cd[3] for cd in view.figure["data"][0]["node"]["customdata"]]


def test_a_view_built_after_a_watched_lookup_failure_is_not_kept(trees, monkeypatch, epoch):
    """S1: the C4 view (state ok, nothing protected) is not memoised, so
    once the lookup works again within the same epoch the view is rebuilt
    and the grafted watched organism is on the chart and marked."""
    results, entries, sample = trees["gtdb"]
    _install(monkeypatch, entries)
    real, calls = tx.watched_taxa, []

    def fails_once(frame, *, profile=None):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("db_taxid")
        return real(frame, profile=profile)

    monkeypatch.setattr(tx, "watched_taxa", fails_once)
    failed, built = _counted(results, sample)
    assert built == 1 and any("db_taxid" in n for n in failed.notes)
    assert "Bacillus_A anthracis" not in _names(failed)
    recovered, built = _counted(results, sample)
    assert built == 1, "the view of a failed watched lookup outlived its cause"
    assert not any("atched organisms could not" in n for n in recovered.notes)
    node = recovered.figure["data"][0]["node"]
    i = _names(recovered).index("Bacillus_A anthracis")
    assert node["color"][i] == WATCHED_COLOR
    # The recovered view is kept as any other.
    assert _counted(results, sample)[1] == 0


def test_a_not_measured_view_is_not_kept(tmp_path, monkeypatch, epoch):
    """S2: a report that becomes readable without moving the epoch (here:
    it leaves its stability window; in a run, a change of permissions moves
    its ctime and not its mtime) is read on the next request."""
    _install(monkeypatch, [])
    results = tmp_path / "results"
    write_report(results, "barcode01", report_text(*small_taxonomy()))
    first, built = _counted(results)
    assert (first.state, built) == ("not_measured", 1)
    from tests.taxonomy_trees import backdate
    backdate(results)
    second, built = _counted(results)
    assert built == 1
    assert second.state == "ok" and second.figure is not None


@pytest.mark.parametrize("unreadable", [False, True], ids=["not_yet", "unreadable"])
def test_the_dash_heading_of_not_measured_follows_its_cause(unreadable):
    """S3: "No Classification Data Yet" implies waiting; a report that could
    not be read is headed as such."""
    from nanometa_live.app.tabs.taxonomy_render import render_taxonomy
    message = (tx.not_measured_message(False, 1) if unreadable
               else tx.not_measured_message(False, 0))
    view = tx.TaxonomyView(tx.STATE_NOT_MEASURED, message, sample="barcode01",
                           settings=_settings(), presets=tx.TAXONOMY_PRESETS,
                           min_reads_hint="")
    text = str(render_taxonomy(view)[1])
    assert message in text
    if unreadable:
        assert "Yet" not in text
        assert "Classification Report Could Not Be Read" in text
    else:
        assert "No Classification Data Yet" in text


def test_a_new_epoch_drops_the_older_views_of_the_same_folder(trees, monkeypatch, epoch):
    """S4: a view of an earlier epoch can never be asked for again, so a
    new epoch's insert drops the earlier views of that folder; another
    folder's views stay."""
    small, small_entries, sample = trees["small"]
    gtdb, _gtdb_entries, _ = trees["gtdb"]
    _install(monkeypatch, small_entries)
    _view(small, sample)
    _view(small, sample, view="sunburst")
    _view(gtdb, sample)
    folders = [(k[0], k[1]) for k in tx._view_memo]
    assert folders == [(os.path.realpath(small), 5)] * 2 + [(os.path.realpath(gtdb), 5)]
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    _view(small, sample)
    folders = [(k[0], k[1]) for k in tx._view_memo]
    assert folders == [(os.path.realpath(gtdb), 5), (os.path.realpath(small), 6)]


SUBSPECIES_NOTE_ONE = ("1 watched subspecies is counted within its species; choose "
                       "Subspecies Focus to mark it.")


def test_a_watched_subspecies_not_drawn_is_stated(trees, monkeypatch):
    """Ruling T8-a: under levels that stop above the subspecies, a watched
    subspecies in the report is counted in its species node, unmarked; the
    view says so. Under Subspecies Focus it is drawn and marked: no note.
    Without a watched subspecies: no note. The figure is unchanged."""
    results, entries, sample = trees["small"]
    _install(monkeypatch, SUBSPECIES_WATCHLIST)
    default = _view(results, sample, view="sankey")
    assert SUBSPECIES_NOTE_ONE in default.notes
    assert _view(results, sample, view="sunburst").notes == default.notes
    focus = _view(results, sample, view="sankey", preset="subspecies_focus")
    assert not any("subspecies" in n for n in focus.notes)
    _install(monkeypatch, entries)   # F. tularensis, a species entry
    assert not any("subspecies" in n for n in _view(results, sample).notes)


def test_the_subspecies_note_counts_its_subspecies():
    assert tx.watched_subspecies_note(1) == SUBSPECIES_NOTE_ONE
    assert tx.watched_subspecies_note(3) == (
        "3 watched subspecies are counted within their species; choose "
        "Subspecies Focus to mark them.")
    assert tx.watched_subspecies_note(0) is None


# --------------------------------------------------------------------------- #
# Residuals of the whole-branch review: every watched organism the levels do
# not draw is stated, and the load_failure view is kept
# --------------------------------------------------------------------------- #

RANK_NOTE_ONE = ("1 watched organism is counted within an ancestor the chart draws; "
                 "the selected levels do not include its rank.")


def _rank_note(count):
    if count == 1:
        return RANK_NOTE_ONE
    return (f"{count} watched organisms are counted within ancestors the chart draws; "
            "the selected levels do not include their ranks.")


def _serovar(tmp_path):
    from tests.taxonomy_trees import serovar_tree
    results = tmp_path / "results"
    return results, serovar_tree(results)


def test_a_watched_serovar_is_stated_under_every_preset(tmp_path, monkeypatch):
    """A watched S2 (S. Typhi, under subspecies enterica, S1, under the
    species) is drawn under no preset: each states it with the rank-neutral
    note and none advises Subspecies Focus, which would not draw it either."""
    results, entries = _serovar(tmp_path)
    _install(monkeypatch, entries)
    for preset in tx.TAXONOMY_PRESETS:
        got = _view(results, preset=preset)
        assert got.state == "ok", preset
        assert RANK_NOTE_ONE in got.notes, preset
        assert not any("Subspecies Focus" in n for n in got.notes), preset
        assert not any("subspecies" in n for n in got.notes), preset


def test_a_watched_species_under_overview_is_stated(trees, monkeypatch):
    """Overview (D, K, P, C) draws no species: a watched species is counted
    within its class, and the view says so. Under the standard levels it is
    drawn and marked: no note."""
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)       # F. tularensis, a species entry
    overview = _view(results, sample, preset="overview")
    assert overview.notes == (RANK_NOTE_ONE,)
    # The ancestor the note refers to is on the chart.
    assert "Gammaproteobacteria" in _names(overview)
    assert _view(results, sample, preset="standard").notes == ()


def test_a_watched_subspecies_under_overview_names_no_species(trees, monkeypatch):
    """Under overview the nearest drawn ancestor of a subspecies is its
    class, not its species: the note does not say "species"."""
    results, _entries, sample = trees["small"]
    _install(monkeypatch, SUBSPECIES_WATCHLIST)
    overview = _view(results, sample, preset="overview")
    assert overview.notes == (
        "1 watched subspecies is counted within an ancestor the chart draws; "
        "choose Subspecies Focus to mark it.",)
    assert not any("species;" in n or "its species" in n for n in overview.notes)
    assert _view(results, sample, preset="subspecies_focus").notes == ()
    assert _view(results, sample, preset="standard").notes == (SUBSPECIES_NOTE_ONE,)


def test_watched_subspecies_and_serovars_are_counted_once_each(tmp_path, monkeypatch):
    """A watched S1 and two watched S2 under the standard levels: the S1 in
    the subspecies sentence, the two S2 in the rank-neutral one, never both.
    Under overview the watched species joins the rank-neutral count; under
    Subspecies Focus the S1 and the species are drawn."""
    from tests.taxonomy_trees import PARATYPHI_A, TYPHI
    results, _entries = _serovar(tmp_path)
    _install(monkeypatch, [
        {"name": SUBSPECIES, "taxid": 119857, "threat_level": "high", "enabled": True},
        {"name": TYPHI, "taxid": 90370, "threat_level": "high", "enabled": True},
        {"name": PARATYPHI_A, "taxid": 54388, "threat_level": "high", "enabled": True},
        {"name": "Escherichia coli", "taxid": 562, "threat_level": "low", "enabled": True},
    ])
    assert _view(results, preset="standard").notes == (SUBSPECIES_NOTE_ONE, _rank_note(2))
    assert _view(results, preset="overview").notes == (
        "1 watched subspecies is counted within an ancestor the chart draws; "
        "choose Subspecies Focus to mark it.", _rank_note(3))
    assert _view(results, preset="subspecies_focus").notes == (_rank_note(2),)


def test_the_rank_note_counts_its_organisms():
    assert tx.watched_undrawn_note(0) is None
    assert tx.watched_undrawn_note(1) == RANK_NOTE_ONE
    assert tx.watched_undrawn_note(4) == _rank_note(4)
    assert tx.watched_subspecies_note(2, species_drawn=False) == (
        "2 watched subspecies are counted within ancestors the chart draws; "
        "choose Subspecies Focus to mark them.")


def test_a_view_built_while_the_watchlist_cannot_load_is_kept(trees, monkeypatch, epoch):
    """The load failure is part of the memo key and the load is retried on
    every request, so the view can be kept: a second request in the epoch
    is a hit, and a recovered load (a different key) builds again."""
    from nanometa_live.viewmodels import organisms as om
    results, entries, sample = trees["small"]
    _install(monkeypatch, entries)
    failure = ["watchlists folder unreadable"]
    monkeypatch.setattr(om, "_ensure_watchlist_loaded", lambda config, snap: failure[0])
    first, built = _counted(results, sample)
    assert built == 1 and any("unreadable" in n for n in first.notes)
    again, built = _counted(results, sample)
    assert (again is first, built) == (True, 0)
    failure[0] = None
    recovered, built = _counted(results, sample)
    assert built == 1
    assert not any("could not be loaded" in n for n in recovered.notes)


def test_a_watched_organism_outside_the_selected_domains_is_not_said_to_be_drawn(
        tmp_path, monkeypatch):
    """The note says the organism is counted within an ancestor the chart
    draws; with its domain left out nothing of its lineage is drawn, so the
    note is not given. With its domain selected it is."""
    results, entries = _serovar(tmp_path)
    _install(monkeypatch, entries)
    assert _view(results, domains="Eukaryota").notes == ()
    assert _view(results, domains="Bacteria").notes == (RANK_NOTE_ONE,)


def test_the_ancestor_the_note_names_is_drawn_under_a_high_minimum(tmp_path, monkeypatch):
    """Watched organisms and their ancestors are exempt from the minimum and
    the cap, so the ancestor the note refers to is on the chart even when
    its reads are below the minimum."""
    results, entries = _serovar(tmp_path)
    _install(monkeypatch, entries)
    for view in ("sankey", "sunburst"):
        got = _view(results, view=view, preset="subspecies_focus", min_reads="5000",
                    max_taxa="5")
        assert got.notes == (RANK_NOTE_ONE,)
        if view == "sankey":
            names = _names(got)
        else:
            names = got.figure["data"][0]["labels"]
        assert any("Salmonella enterica subsp. enterica" in n for n in names), view
