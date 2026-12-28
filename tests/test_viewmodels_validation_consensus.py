"""The Consensus sub-tab of the Validation page (plan 3f Task 4).

``gather_consensus`` states what Dash's Consensus sub-tab shows (the selector
grouped by sample, its default, each result's statistics, caption or "no
consensus" warning) from ``collect_consensus_results``, with the corrections
V17 (an empty state names its cause, through the Validation view's
diagnosis), V19 (the masked share carries a caution level above 10% of the
consensus) and V7 (a name looked up through an NCBI taxid only where the
database's taxids are NCBI's). ``fasta_for`` opens a FASTA only as a regular
file inside ``validation/consensus/``, through the Reports page's confined
walk (V21).

The oracle is what Dash showed before the view existed
(``tests/fixtures/validation_consensus_oracle``, recorded by its
``record_oracle.py`` over ``tests/validation_trees.CONSENSUS_TREES``).
"""
import json
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.utils import loader_utils, reports_loader
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import validation as vv
from nanometa_live.viewmodels import validation_consensus as vcons
from tests.organism_trees import build_watchlist_manager
from tests.validation_trees import (
    CONSENSUS_TREES,
    GTDB_ANTHRACIS,
    GTDB_ENTRIES,
    NCBI_ANTHRACIS,
    config_for,
    write_consensus_cases,
)

pytestmark = pytest.mark.unit

ORACLE = json.loads((Path(__file__).parent / "fixtures" / "validation_consensus_oracle"
                     / "oracle.json").read_text())
ALL = "All Samples"
NCBI = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}
NOT_NCBI = {"taxids_are_ncbi": False, "generates_gtdb_variants": True}
MISSING = "/no/such/nanometa/results"
#: The cases whose empty state V17 words by its cause (Dash: one text).
V17_CASES = {"minimap2_only|All Samples", "minimap2_only|barcode01",
             "consensus_cases|disabled", "consensus_cases|barcode99", "missing_folder"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager([]))
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name, (writer, _samples) in CONSENSUS_TREES.items():
        results = tmp_path_factory.mktemp(f"cons_{name}") / "results"
        writer(results)
        built[name] = results
    return built


@pytest.fixture
def epoch(monkeypatch):
    """A loader epoch above 0, so the memo is in use."""
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    return loader_utils


def _consensus(results, sample=ALL, *, config=None, profile=NCBI, running=False,
               **overrides):
    return vcons.gather_consensus(
        config=config if config is not None else config_for(results, **overrides),
        backend_status={"running": running}, sample=sample, main_dir=str(results),
        profile=profile)


def _case(case, trees):
    """(results, sample, entries, flags, config) of an oracle case."""
    from tests.fixtures.validation_consensus_oracle.record_oracle import cases
    for name, tree, sample, entries, flags, overrides in cases():
        if name == case:
            results = trees[tree] if tree else MISSING
            return results, sample, entries, flags, config_for(results, **overrides)
    raise KeyError(case)


def _dash_key(row):
    return f"{row.sample_id}_{row.taxid}"


def _stat_texts(row):
    """The statistics' texts as Dash rendered them, in document order."""
    if row.warning is not None:
        return [row.warning]
    out = []
    for label, text, _level in row.badges:
        out += [text, label]
    return out + [row.caption]


# --------------------------------------------------------------------------- #
# The oracle: what Dash showed, recorded before any Dash helper changed
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", sorted(k for k in ORACLE if k != "layout_empty_texts"))
def test_the_view_states_what_dash_shows(trees, monkeypatch, case):
    results, sample, entries, flags, config = _case(case, trees)
    recorded = ORACLE[case]
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager(list(entries)))
    view = _consensus(results, sample, config=config, profile=flags)
    shown = [o for o in recorded["selector"]["options"] if not o.get("disabled")]
    headers = [o["label"] for o in recorded["selector"]["options"] if o.get("disabled")]
    if case in V17_CASES:
        # Dash drew a disabled run's consensus; V17 names the diagnosis.
        assert view.rows == () and view.default_key is None
        assert view.consensus_title and view.consensus_message
        return
    assert view.state == "ok" and view.consensus_state == "results"
    assert [(_dash_key(r), r.label) for r in view.rows] == [
        (o["value"], o["label"]) for o in shown]
    assert [g.header for g in view.groups] == headers
    assert [g.label for g in view.groups] == [h.strip("- ").strip() for h in headers]
    default = next(r for r in view.rows if r.key == view.default_key)
    assert _dash_key(default) == recorded["selector"]["value"]
    for row in view.rows:
        entry = recorded["entries"][_dash_key(row)]
        assert _stat_texts(row) == entry["stats"], row.key
        assert row.has_sequence == (row.warning is None)
        download = entry["download"]
        if "filename" in download:
            assert row.fasta_name
            assert f"{row.sample_id}_taxid{row.taxid}_consensus.fasta" == download["filename"]
        else:
            assert row.fasta_name is None


def test_the_empty_states_follow_the_diagnosis(trees, tmp_path):
    """V17: Dash had one text for every empty state. A diagnostic view is the
    Validation view's diagnosis; a run that validated without consensus
    generation says so in Dash's words; a sample without a consensus while
    others have one says that."""
    layout_title, layout_message = ORACLE["layout_empty_texts"]
    empty = tmp_path / "empty" / "results"
    empty.mkdir(parents=True)
    causes = {
        "disabled": (trees["consensus_cases"], {"blast_validation": False}, False),
        "no_results_dir": (MISSING, {}, False),
        "no_species": (empty, {}, False),
        "no_results_viz": (empty, {"visualization_only": True}, True),
    }
    seen = set()
    for code, (results, overrides, running) in causes.items():
        config = config_for(results, **overrides)
        view = _consensus(results, config=config, running=running)
        validation = vv.gather_validation(
            config=config, backend_status={"running": running}, sample=ALL,
            main_dir=str(results), profile=NCBI)
        assert view.state == "diagnostic", code
        assert view.diagnosis == validation.diagnosis
        assert (view.message, view.consensus_state) == (validation.message, "none")
        assert view.consensus_message == validation.message
        assert view.rows == () and view.default_key is None
        seen.add(view.diagnosis.code)
    assert len(seen) == len(causes), seen
    assert _consensus(MISSING).consensus_title == "Results Directory Missing"
    viz = _consensus(empty, visualization_only=True)
    assert viz.consensus_title == layout_title  # "No Validation Results" in consensus terms
    # Validation ran, consensus generation did not: Dash's words.
    ran = _consensus(trees["minimap2_only"], method="minimap2")
    assert (ran.state, ran.consensus_state) == ("ok", "not_generated")
    assert (ran.consensus_title, ran.consensus_message) == (layout_title, layout_message)
    # A sample without a consensus while other samples have one.
    other = _consensus(trees["consensus_cases"], "barcode99")
    assert (other.state, other.consensus_state) == ("ok", "sample_without_results")
    assert other.consensus_title == layout_title
    assert other.consensus_message == (
        "No consensus sequences for barcode99. 7 consensus results exist for "
        "other samples.")
    # With results: no empty-state words.
    full = _consensus(trees["consensus_cases"])
    assert (full.consensus_title, full.consensus_message) == (None, None)


def test_the_not_generated_sentence_names_its_cause(trees, epoch):
    """S-M2 of the final review: Dash's sentence asks the operator to enable
    generate_consensus, which is false when it is already on. With it on and
    a validation method that maps reads, no statistics file has been written
    yet; with it on and BLAST alone, no read mapping builds one. Each is its
    own sentence, also through the memo."""
    layout_title, layout_message = ORACLE["layout_empty_texts"]
    results = trees["minimap2_only"]
    off = _consensus(results, method="minimap2")
    assert (off.consensus_state, off.consensus_message) == ("not_generated", layout_message)
    for method in ("minimap2", "both"):
        on = _consensus(results, method=method, generate_consensus=True)
        assert (on.state, on.consensus_state) == ("ok", "not_generated"), method
        assert on.consensus_title == layout_title
        assert on.consensus_message == vcons.NOT_YET_WRITTEN_MESSAGE, method
        assert "Enable consensus generation" not in on.consensus_message
    blast = _consensus(results, method="blast", generate_consensus=True)
    assert (blast.state, blast.consensus_message) == ("ok", vcons.NEEDS_READ_MAPPING_MESSAGE)
    assert vcons._not_generated_message(
        {"generate_consensus": True, "validation_method": "blast"}) == (
        vcons.NEEDS_READ_MAPPING_MESSAGE)
    assert vcons._not_generated_message({"generate_consensus": "yes"}) == (
        vcons.NOT_YET_WRITTEN_MESSAGE)
    assert vcons._not_generated_message({}) == layout_message
    # The memo keeps one view per cause.
    assert _consensus(results, method="minimap2").consensus_message == layout_message


def test_the_batch_view_says_the_consensus_is_the_run_so_far(trees, epoch):
    """F-4 of the final review: the consensus is built from the run so far.
    Asked for under the single-batch view of a run with per-batch outputs,
    the view carries a sentence that says so, and the same rows; under the
    cumulative view, or where no per-batch output exists (the batch view
    does not apply), none."""
    results = trees["consensus_cases"]
    assert vv.enumerate_batch_ids(str(results))
    cumulative = _consensus(results)
    assert cumulative.horizon_note is None
    batch = vcons.gather_consensus(
        config=config_for(results), backend_status={"running": False}, sample=ALL,
        main_dir=str(results), profile=NCBI, view_mode="batch")
    assert batch.horizon_note == vcons.RUN_SO_FAR_NOTE
    assert batch.rows == cumulative.rows and batch.rows
    unbatched = trees["minimap2_only"]
    assert not vv.enumerate_batch_ids(str(unbatched))
    assert vcons.gather_consensus(
        config=config_for(unbatched, "minimap2"), backend_status={"running": False},
        sample=ALL, main_dir=str(unbatched), profile=NCBI,
        view_mode="batch").horizon_note is None
    # The memo keeps the view without the sentence.
    assert _consensus(results).horizon_note is None


def test_masked_n_above_10_percent_is_a_caution(trees):
    """V19: Dash computed a warning colour above 10% and ignored it. The
    level is sent with the badge, and a caution carries a sentence."""
    view = _consensus(trees["consensus_cases"])
    rows = {(r.sample_id, r.taxid): r for r in view.rows}

    def masked(row):
        return next(b for b in row.badges if b[0] == "Masked (N)")

    high = rows[("barcode02", 1639)]
    assert masked(high) == ("Masked (N)", "20.0%", "caution")
    assert high.caution_text == (
        "Caution: 20.0% of the consensus is masked N (more than 10%); the read "
        "depth was below the threshold at those positions.")
    for key in (("barcode01", 1773), ("barcode02", 263), ("barcode05", 263)):
        assert masked(rows[key])[2] == "neutral" and rows[key].caution_text is None
    assert {b[2] for r in view.rows for b in r.badges if b[0] != "Masked (N)"} == {"neutral"}
    # Exactly 10% is not above it, as in Dash.
    assert vcons.masked_level(100, 1000) == "neutral"
    assert vcons.masked_level(101, 1000) == "caution"
    assert vcons.masked_level(0, 0) == "neutral"
    none = rows[("barcode03", 562)]
    assert none.badges == () and none.caption == "" and none.caution_text is None


def test_the_selector_names_are_gated(trees, monkeypatch):
    """V7 in the consensus selector: on a database whose taxids are not
    NCBI's, a nameless consensus at the database node 4005020 takes its
    entry's name, and one at 1392 (another organism's node there) does not;
    on an NCBI database both do."""
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    for flags, expected in (
            (NOT_NCBI, {GTDB_ANTHRACIS: "Bacillus anthracis",
                        NCBI_ANTHRACIS: f"taxid {NCBI_ANTHRACIS}"}),
            (NCBI, {GTDB_ANTHRACIS: "Bacillus anthracis",
                    NCBI_ANTHRACIS: "Bacillus anthracis"})):
        view = _consensus(trees["consensus_cases"], "barcode04", profile=flags)
        assert {r.taxid: r.species for r in view.rows} == expected
    view = _consensus(trees["consensus_cases"], "barcode04", profile=NOT_NCBI)
    assert [r.label for r in view.rows] == [
        f"taxid {NCBI_ANTHRACIS}", f"Bacillus anthracis (taxid {GTDB_ANTHRACIS})"]


# --------------------------------------------------------------------------- #
# The FASTA (V21)
# --------------------------------------------------------------------------- #

def _row(view, sample, taxid):
    return next(r for r in view.rows if (r.sample_id, r.taxid) == (sample, taxid))


def _read(opened):
    try:
        return b"".join(opened.chunks())
    finally:
        opened.close()


def test_the_fasta_is_streamed_from_the_consensus_folder(tmp_path):
    results = tmp_path / "results"
    write_consensus_cases(results)
    view = _consensus(results)
    row = _row(view, "barcode05", 263)
    opened = vcons.fasta_for(str(results), row)
    expected = (results / "validation" / "consensus"
                / "barcode05_taxid263.consensus.fasta").read_bytes()
    assert opened.media_type == "text/plain" and opened.size == len(expected)
    assert _read(opened) == expected
    # No FASTA on disk, no consensus: nothing is opened.
    assert vcons.fasta_for(str(results), _row(view, "barcode02", 263)) is None
    assert vcons.fasta_for(str(results), _row(view, "barcode03", 562)) is None


def test_a_fasta_that_is_a_link_or_outside_the_folder_is_refused(tmp_path):
    """Review Focus 4: a FASTA that is a symbolic link (even one pointing at
    a readable file), a consensus folder that is a link out of the results
    folder, and a name that leaves the folder are all refused, and no file
    outside is opened."""
    from dataclasses import replace
    results = tmp_path / "results"
    write_consensus_cases(results)
    secret = tmp_path / "secret.fasta"
    secret.write_text(">secret\nACGT\n")
    cdir = results / "validation" / "consensus"
    fasta = cdir / "barcode05_taxid263.consensus.fasta"
    fasta.unlink()
    fasta.symlink_to(secret)
    view = _consensus(results)
    row = _row(view, "barcode05", 263)
    assert row.fasta_name == "barcode05_taxid263.consensus.fasta"
    assert vcons.fasta_for(str(results), row) is None
    for name in ("../../../secret.fasta", "..", ".", "a/b.fasta", ""):
        assert vcons.fasta_for(str(results), replace(row, fasta_name=name)) is None, name
    # The consensus folder itself a link to a folder outside the results.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "barcode01_taxid1773.consensus.fasta").write_text(">x\nAC\n")
    (outside / "barcode01_taxid1773.consensus_stats.json").write_text(
        (cdir / "barcode01_taxid1773.consensus_stats.json").read_text())
    other = tmp_path / "other" / "results"
    (other / "validation").mkdir(parents=True)
    (other / "validation" / "consensus").symlink_to(outside, target_is_directory=True)
    row = vcons.ConsensusRow(
        key="barcode01|1773", sample_id="barcode01", taxid=1773, species="x", label="x",
        has_sequence=True, warning=None, badges=(), caption="", caution_text=None,
        fasta_name="barcode01_taxid1773.consensus.fasta")
    with patch("builtins.open", side_effect=AssertionError("open() called")):
        assert vcons.fasta_for(str(other), row) is None


def test_the_fasta_and_the_reports_share_one_walk(tmp_path):
    """Ruling 4: the FASTA is opened through the helper ``open_report_file``
    uses, not a second implementation of the walk."""
    results = tmp_path / "results"
    write_consensus_cases(results)
    (results / "multiqc").mkdir()
    (results / "multiqc" / "multiqc_report.html").write_text("<html></html>")
    row = _row(_consensus(results), "barcode05", 263)
    with patch.object(reports_loader, "open_file_beneath",
                      wraps=reports_loader.open_file_beneath) as walk:
        _read(vcons.fasta_for(str(results), row))
        reports_loader.open_report_file(str(results), "multiqc").close()
    assert walk.call_count == 2
    assert [c.args[1] for c in walk.call_args_list] == [
        ("validation", "consensus", "barcode05_taxid263.consensus.fasta"),
        ("multiqc", "multiqc_report.html")]


# --------------------------------------------------------------------------- #
# Failures, the memo, resets
# --------------------------------------------------------------------------- #

def test_a_failure_is_the_error_state(trees, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret text")

    monkeypatch.setattr(vcons, "collect_consensus_results", boom)
    view = _consensus(trees["consensus_cases"])
    assert view.state == "error"
    assert view.message == vcons.ERROR_PREFIX + "RuntimeError."
    assert "secret" not in view.message
    assert view.rows == () and view.consensus_state == "none"
    assert view.consensus_message == view.message


def test_the_view_reads_only_the_consensus_collector(trees, monkeypatch):
    """Consensus comes only through ``collect_consensus_results``."""
    calls = []
    real = vcons.collect_consensus_results
    monkeypatch.setattr(vcons, "collect_consensus_results",
                        lambda *a, **k: calls.append(a) or real(*a, **k))
    _consensus(trees["consensus_cases"], "barcode01")
    assert len(calls) == 1


def _counted(results, sample=ALL, **kwargs):
    with patch.object(vcons, "_build", wraps=vcons._build) as build:
        view = _consensus(results, sample, **kwargs)
    return view, build.call_count


def test_one_build_per_key(trees, monkeypatch, epoch):
    results = trees["consensus_cases"]
    first, built = _counted(results)
    assert built == 1
    again, built = _counted(results)
    assert (again is first, built) == (True, 0)
    assert _counted(results, "barcode01")[1] == 1
    assert _counted(results, profile=NOT_NCBI)[1] == 1
    monkeypatch.setattr(vcons, "mapping_collection_signature", lambda c: "moved")
    assert _counted(results)[1] == 1
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    assert _counted(results)[1] == 1
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    assert _counted(results)[1] == 1
    assert [k[:2] for k in vcons._view_memo] == [(os.path.realpath(results), 6)]
    monkeypatch.setattr(epoch, "_freshness_epoch", 0)
    assert [_counted(results)[1] for _ in range(2)] == [1, 1]


def test_a_view_is_memoised_only_when_ok(trees, monkeypatch, epoch):
    results = trees["consensus_cases"]
    _consensus(results, blast_validation=False)
    assert not vcons._view_memo

    def boom(*_args, **_kwargs):
        raise RuntimeError("no")

    with patch.object(vcons, "collect_consensus_results", boom):
        assert _consensus(results).state == "error"
    assert not vcons._view_memo
    assert _consensus(results).state == "ok"
    assert len(vcons._view_memo) == 1


def test_concurrent_first_readers_build_once(trees, monkeypatch, epoch):
    results = trees["consensus_cases"]
    built, real = [], vcons._build

    def build(*args, **kwargs):
        built.append(1)
        time.sleep(0.2)
        return real(*args, **kwargs)

    monkeypatch.setattr(vcons, "_build", build)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(_consensus(results))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(v is out[0] for v in out)


def test_at_most_16_entries(trees, epoch):
    """At most 16 views, the least recently used evicted first (the MAPQ
    floor moves the criteria line, which is in the key)."""
    results = trees["consensus_cases"]
    first = _consensus(results, minimap2_min_mapq=0)
    for n in range(1, 16):
        _consensus(results, minimap2_min_mapq=n)
    assert _consensus(results, minimap2_min_mapq=0) is first
    for n in range(16, 20):
        _consensus(results, minimap2_min_mapq=n)
    assert len(vcons._view_memo) == 16
    assert _counted(results, minimap2_min_mapq=0)[1] == 0
    assert _counted(results, minimap2_min_mapq=1)[1] == 1


def test_a_hit_does_not_wait_behind_another_keys_build(trees, monkeypatch, epoch):
    results = trees["consensus_cases"]
    first = _consensus(results)
    entered, release = threading.Event(), threading.Event()
    real = vcons._build

    def build(*args, **kwargs):
        entered.set()
        release.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(vcons, "_build", build)
    builder = threading.Thread(target=lambda: _consensus(results, "barcode01"))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(_consensus(results)))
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


def test_older_epochs_are_dropped(trees, monkeypatch, epoch):
    cases, other = trees["consensus_cases"], trees["minimap2_only"]
    _consensus(cases)
    _consensus(cases, "barcode01")
    _consensus(other)
    assert [(k[0], k[1]) for k in vcons._view_memo] == (
        [(os.path.realpath(cases), 5)] * 2 + [(os.path.realpath(other), 5)])
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    _consensus(cases)
    assert [(k[0], k[1]) for k in vcons._view_memo] == [
        (os.path.realpath(other), 5), (os.path.realpath(cases), 6)]


def test_memo_is_reset_by_both_paths(trees, epoch):
    from scripts.perf import instrument
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _consensus(trees["consensus_cases"])
        assert vcons._view_memo
        reset()
        assert not vcons._view_memo, reset


def test_the_view_module_imports_no_web_framework():
    src = Path(vcons.__file__).read_text()
    assert "pydantic" not in src and "fastapi" not in src


def test_a_view_is_plain_data(trees):
    json.dumps(asdict(_consensus(trees["consensus_cases"])), default=dict)


def test_the_download_is_offered_only_for_a_fasta_on_disk(trees, tmp_path):
    """A result is offered for download only when its FASTA is on disk (Dash
    offered every result and answered "No Consensus" with Dash's sentence
    after the click). A result with a sequence whose FASTA is missing states
    Dash's sentence; a result without a consensus has its warning and no
    note. Agrees with the oracle's download outcomes."""
    view = _consensus(trees["consensus_cases"])
    recorded = ORACLE["consensus_cases|All Samples"]["entries"]
    for row in view.rows:
        download = recorded[_dash_key(row)]["download"]
        assert row.fasta_available == ("filename" in download), row.key
        if row.fasta_available:
            assert row.fasta_note is None, row.key
        elif row.has_sequence:
            assert row.fasta_note == download["toast"]["message"], row.key
        else:
            assert row.fasta_note is None and row.warning, row.key
    missing = next(r for r in view.rows if r.key == "barcode02|263")
    assert missing.fasta_note == "This organism has no consensus sequence on disk."

    # C7: a FASTA that is a symbolic link (here to a file outside the
    # results), or one inside a consensus folder that is a link, is not
    # offered: the download serves only a regular file reached without a link.
    linked = tmp_path / "linked" / "results"
    write_consensus_cases(linked)
    outside = tmp_path / "outside.fasta"
    outside.write_text(">outside\nACGT\n")
    fasta = linked / "validation" / "consensus" / "barcode05_taxid263.consensus.fasta"
    fasta.unlink()
    fasta.symlink_to(outside)
    row = next(r for r in _consensus(linked).rows if r.key == "barcode05|263")
    assert row.has_sequence and not row.fasta_available
    assert row.fasta_note == vcons.NO_FASTA_NOTE
    assert vcons.fasta_for(str(linked), row) is None
    moved = tmp_path / "moved" / "results"
    write_consensus_cases(moved)
    real = tmp_path / "real_consensus"
    (moved / "validation" / "consensus").rename(real)
    (moved / "validation" / "consensus").symlink_to(real, target_is_directory=True)
    clear_all_loader_caches()
    rows = _consensus(moved).rows
    assert rows and not any(r.fasta_available for r in rows)


def test_the_view_carries_the_banner_lines_of_its_validation_view(trees):
    """The Consensus response carries the Validation view's scope and
    criteria lines, as the Genome Coverage response does, so the page's
    banner needs no second request; an error view has none."""
    results = trees["consensus_cases"]
    for sample in (ALL, "barcode02", "barcode99"):
        view = _consensus(results, sample)
        validation = vv.gather_validation(
            config=config_for(results), backend_status={"running": False}, sample=sample,
            main_dir=str(results), profile=NCBI)
        assert (view.scope_text, view.criteria_text) == (
            validation.scope_text, validation.criteria_text), sample
        assert view.scope_text and view.criteria_text
    disabled = _consensus(results, blast_validation=False)
    assert disabled.state == "diagnostic" and disabled.scope_text
    error = vcons.error_consensus(None, "x")
    assert (error.scope_text, error.criteria_text) == ("", "")


def test_a_criteria_change_reaches_a_memoised_view(trees, epoch):
    """The banner lines follow the configuration, which the memo key does
    not otherwise hold: a changed MAPQ floor in one epoch gives the new
    criteria line."""
    results = trees["consensus_cases"]
    first = _consensus(results)
    again = _consensus(results, minimap2_min_mapq=25)
    assert "MAPQ >= 10" in first.criteria_text
    assert "MAPQ >= 25" in again.criteria_text
    assert _consensus(results) is first
