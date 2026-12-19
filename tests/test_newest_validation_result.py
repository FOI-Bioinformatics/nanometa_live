"""Which of two files holds a pair's newest validation result (ruling R18).

``validation/validation_results.json`` is written when a run or an on-demand
check ends; the pair's own files are rewritten for every batch of a real-time
run. After a Continue the aggregate is the older of the two until the session
ends, and for good when the run is stopped. The Validation page's parser and
the Organisms page's loader take the newer one by the same rule.
"""

import json
import os
import time
from pathlib import Path

import pytest

from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationParser, get_validation_parser, reset_validation_parsers)
from nanometa_live.core.parsers.pair_files import PUBLISH_DELAY_S
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.validation_loaders import (
    load_blast_validation_data)

pytestmark = pytest.mark.unit

NAME = "Francisella tularensis"
RUN_END = 3600        #: age of the aggregate, in seconds
BATCH = 600           #: age of a batch's result after the Continue


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    loader_utils.clear_all_loader_caches()
    reset_validation_parsers()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    yield
    loader_utils.clear_all_loader_caches()


def _write(path: Path, text: str, age: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    then = time.time() - age
    os.utime(path, (then, then))


def _aggregate(results: Path, entries, age=RUN_END) -> None:
    """``entries``: {sample: {taxid: (reads, hits)}}, checked with both
    methods, as AGGREGATE_VALIDATION_RESULTS writes them."""
    _write(results / "validation" / "validation_results.json", json.dumps({
        "timestamp": "2026-12-01T00:00:00", "validation_method": "both",
        "results": {sample: {str(taxid): {
            "taxid": taxid, "species": NAME, "validation_method": "blast",
            "kraken_reads": reads, "extracted_reads": reads,
            "blast_hits": hits, "hit_rate": hits / reads,
            "avg_identity": 97.0, "avg_coverage": 0.9,
            "validation_status": "confirmed" if hits / reads >= 0.8 else "rejected",
            "minimap2_mapped": hits, "minimap2_hit_rate": hits / reads,
            "minimap2_identity": 96.0, "minimap2_status": "confirmed"}
            for taxid, (reads, hits) in by_taxid.items()}
            for sample, by_taxid in entries.items()}}), age)


def _blast(results: Path, sample, taxid, reads, hits, age, stats=True) -> None:
    stem = results / "validation" / "blast" / f"{sample}_taxid{taxid}"
    _write(stem.with_name(stem.name + ".blast.tsv"), "".join(
        f"r{i}\tNZ_1\t99.0\t500\t0\t0\t1\t500\t1\t500\t1e-50\t900\t500\t100000\t99\n"
        for i in range(hits)), age)
    if stats:
        _write(stem.with_name(stem.name + ".blast_stats.json"), json.dumps({
            "sample_id": sample, "taxid": taxid, "validation_method": "blast",
            "total_reads": reads, "blast_hits": hits, "hit_rate": hits / reads,
            "avg_identity": 99.0, "avg_coverage": 0.99,
            "validation_status": "confirmed"}), age)


def _minimap2(results: Path, sample, taxid, reads, hits, age, **over) -> None:
    _write(results / "validation" / "minimap2"
           / f"{sample}_taxid{taxid}.minimap2_stats.json", json.dumps({
               "sample_id": sample, "taxid": taxid,
               "validation_method": "minimap2", "total_reads": reads,
               "mapped_reads": hits, "hit_rate": hits / reads,
               "avg_mapq": 58.0, "avg_identity": 98.0, "avg_coverage": 0.95,
               "validation_status": "confirmed", "ref_name": "NZ_1",
               "ref_length": 100000, **over}), age)


def _parsed(results: Path):
    """{(sample, taxid, method): (validated, of)} of the Validation page."""
    return {(r.sample_id, r.taxid, r.validation_method):
            (r.validated_reads, r.total_reads)
            for r in ValidationParser(str(results)).get_validation_results()}


def _badges(results: Path, sample=None, taxid=263):
    """((validated, of) by BLAST, (validated, of) by minimap2) of the card."""
    loader_utils.clear_all_loader_caches()
    one = load_blast_validation_data(str(results), [], sample)[taxid]
    return ((one["validated_reads"], one["total_reads"]),
            (one.get("minimap2_validated_reads"),
             one.get("minimap2_total_reads", one["total_reads"])))


def test_a_result_newer_than_the_aggregate_is_the_one_shown(tmp_path):
    """The probe of the review: 10 of 100 in the old aggregate, 190 of 200 in
    the pair's own files. Both readers showed 10 of 100."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 10)}})
    _blast(tmp_path, "barcode01", 263, 200, 190, BATCH)
    # Per method: the minimap2 check of the run has not been repeated.
    assert _parsed(tmp_path) == {
        ("barcode01", 263, "blast"): (190, 200),
        ("barcode01", 263, "minimap2"): (10, 100)}
    for sample in ("barcode01", None):
        assert _badges(tmp_path, sample) == ((190, 200), (10, 100))
    _minimap2(tmp_path, "barcode01", 263, 200, 180, BATCH)
    assert _parsed(tmp_path) == {
        ("barcode01", 263, "blast"): (190, 200),
        ("barcode01", 263, "minimap2"): (180, 200)}
    for sample in ("barcode01", None):
        assert _badges(tmp_path, sample) == ((190, 200), (180, 200))


def test_a_stop_after_a_continue_keeps_the_continued_results(tmp_path):
    """A stopped run writes no aggregate. The pair of a later batch is shown
    by its own files, also when the aggregate does not list it, and a pair no
    batch touched by the aggregate."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 90), 632: (80, 70)}})
    for taxid, reads in ((263, 100), (632, 80)):
        _blast(tmp_path, "barcode01", taxid, reads, reads - 10, RUN_END + 5)
        _minimap2(tmp_path, "barcode01", taxid, reads, reads - 10, RUN_END + 5)
    _blast(tmp_path, "barcode01", 263, 300, 280, BATCH)
    _minimap2(tmp_path, "barcode01", 263, 300, 270, BATCH)
    _blast(tmp_path, "barcode02", 263, 500, 450, BATCH)
    assert _parsed(tmp_path) == {
        ("barcode01", 263, "blast"): (280, 300),
        ("barcode01", 263, "minimap2"): (270, 300),
        ("barcode01", 632, "blast"): (70, 80),
        ("barcode01", 632, "minimap2"): (70, 80),
        ("barcode02", 263, "blast"): (450, 500)}
    assert _badges(tmp_path, "barcode01") == ((280, 300), (270, 300))
    assert _badges(tmp_path, "barcode01", 632) == ((70, 80), (70, 80))
    # For all samples the one with the most reads checked stands.
    assert _badges(tmp_path, None)[0] == (450, 500)


@pytest.mark.parametrize("age", [RUN_END + 5, RUN_END, RUN_END - 45])
def test_the_aggregate_of_a_finished_run_decides(tmp_path, age):
    """The pair's files are older than the aggregate, or were copied into the
    results folder a moment after it: every field is the aggregate's, as when
    the pair has no newer file at all."""
    assert RUN_END - age < PUBLISH_DELAY_S
    trees = [tmp_path / "older", tmp_path / "this"]
    for tree, pair_age in zip(trees, (RUN_END + 5, age)):
        _aggregate(tree, {"barcode01": {263: (100, 90)}})
        # Other figures, so that a row from the wrong file is seen.
        _blast(tree, "barcode01", 263, 60, 50, pair_age)
        _minimap2(tree, "barcode01", 263, 60, 40, pair_age)
    older, this = ([r.to_dict() for r in ValidationParser(
        str(tree)).get_validation_results()] for tree in trees)
    assert this == older
    assert {(r["validated_reads"], r["total_reads"]) for r in this} == {(90, 100)}
    assert _badges(trees[1], "barcode01") == ((90, 100), (90, 100))


def test_a_newer_row_holds_nothing_of_the_older_result(tmp_path):
    """Its figures come from its own files. The species name, which those do
    not carry, is the aggregate's; its date and read counts are not."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 10)}})
    _blast(tmp_path, "barcode01", 263, 200, 190, BATCH)
    _minimap2(tmp_path, "barcode01", 263, 200, 180, BATCH, ref_length=1900000)
    rows = {r.validation_method: r for r in ValidationParser(
        str(tmp_path)).get_validation_results()}
    blast, minimap2 = rows["blast"], rows["minimap2"]
    assert (blast.species, minimap2.species) == (NAME, NAME)
    assert (blast.percent_validated, blast.percent_identity_mean,
            blast.coverage_breadth, blast.timestamp) == (95.0, 99.0, 0.99, "")
    assert (minimap2.percent_validated, minimap2.percent_identity_mean,
            minimap2.avg_mapq, minimap2.reference_length,
            minimap2.timestamp) == (90.0, 98.0, 58.0, 1900000, "")
    assert (blast.status.value, minimap2.status.value) == (
        "confirmed", "confirmed")


def test_a_newer_hit_file_without_its_read_count_borrows_none(tmp_path):
    """90 hits against the 100 reads of an earlier check would read as a
    confirmation nobody made."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 10)}})
    _blast(tmp_path, "barcode01", 263, 5000, 90, BATCH, stats=False)
    (blast,) = [r for r in ValidationParser(
        str(tmp_path)).get_validation_results() if r.validation_method == "blast"]
    assert (blast.validated_reads, blast.total_reads) == (90, 0)
    assert blast.status_display == "low"
    assert _badges(tmp_path, "barcode01")[0] == (90, 0)


def test_a_newer_check_that_confirmed_nothing_is_shown(tmp_path):
    """The hit file of such a check is empty."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 90)}})
    _blast(tmp_path, "barcode01", 263, 200, 0, BATCH)
    parser = ValidationParser(str(tmp_path))
    (blast,) = [r for r in parser.get_validation_results()
                if r.validation_method == "blast"]
    assert (blast.validated_reads, blast.total_reads) == (0, 200)
    assert blast.status_display == "low"
    assert parser._results_cache is not None
    assert _badges(tmp_path, "barcode01")[0] == (0, 200)


def test_a_file_being_rewritten_leaves_the_last_result(tmp_path):
    """The pair's file is rewritten for every batch. While it is, the row
    stays what it was: neither gone nor the older aggregate's."""
    _aggregate(tmp_path, {"barcode01": {263: (100, 10)}})
    _blast(tmp_path, "barcode01", 263, 200, 190, BATCH)
    parser = ValidationParser(str(tmp_path))

    def blast():
        (row,) = [r for r in parser.get_validation_results()
                  if r.validation_method == "blast"]
        return row.validated_reads, row.total_reads

    assert blast() == (190, 200)
    _blast(tmp_path, "barcode01", 263, 300, 280, 0)
    assert blast() == (190, 200)
    _blast(tmp_path, "barcode01", 263, 300, 280, 5)
    assert blast() == (280, 300)
    # Without a last one the aggregate's stands for the moment.
    _blast(tmp_path, "barcode01", 263, 300, 280, 0)
    parser = ValidationParser(str(tmp_path))
    assert blast() == (10, 100)


def test_a_kept_parser_and_loader_follow_a_continued_run(tmp_path):
    """The shared parser and the loader's cache, across the epochs the hub
    makes: one per change of the results folder."""
    def seen():
        loader_utils.check_data_freshness(str(tmp_path))
        (row,) = [r for r in get_validation_parser(
            str(tmp_path)).get_validation_results()
            if r.validation_method == "blast"]
        one = load_blast_validation_data(str(tmp_path), [], "barcode01")[263]
        assert (one["validated_reads"], one["total_reads"]) == (
            row.validated_reads, row.total_reads)
        return row.validated_reads, row.total_reads

    _aggregate(tmp_path, {"barcode01": {263: (100, 10)}})
    _blast(tmp_path, "barcode01", 263, 100, 10, RUN_END + 5)
    assert seen() == (10, 100)
    for age, (reads, hits) in ((600, (200, 190)), (500, (300, 280))):
        _blast(tmp_path, "barcode01", 263, reads, hits, age)
        assert seen() == (hits, reads)
    # The session ends: its aggregate is the newest file again.
    _aggregate(tmp_path, {"barcode01": {263: (310, 290)}}, age=400)
    assert seen() == (290, 310)
