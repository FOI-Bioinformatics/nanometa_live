"""The badge of an organism and the Validation page judge a result alike.

Ruling R19 (plan 4g). The badge read the pipeline's own ``validation_status``,
which confirms from half of the reads, so in a real-time run "BLAST Verified"
stood over a result the Validation page calls Partial. Both now show one
``ValidationResult``: figures from the aggregate or the pair's own file, the
status from ``determine_status``.
"""

import json
from pathlib import Path

import pytest

from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationResult, ValidationStatus, get_validation_parser,
    reset_validation_parsers)
from nanometa_live.core.utils import loader_utils, validation_levels
from nanometa_live.core.utils.validation_levels import badge_level
from nanometa_live.core.utils.validation_loaders import (
    load_blast_validation_data)
from nanometa_live.viewmodels.validation import STATUS_WORDS, gather_validation
from tests.organism_trees import backdate, write_blast_result

pytestmark = pytest.mark.unit

TAXID = 263
#: (reads checked, reads with a hit, mean identity) -> the page's status and
#: the badge's level. The pipeline calls 60% and 75% confirmed.
CASES = {
    "95%": ((200, 190, 98.0), "confirmed", "validated"),
    "75%": ((200, 150, 98.0), "partial", "partial"),
    "60%": ((200, 120, 98.0), "partial", "partial"),
    "30%": ((200, 60, 98.0), "low", "failed"),
    "5 of 5": ((5, 5, 98.0), "partial", "partial"),
    "low identity": ((200, 190, 85.0), "partial", "partial"),
    "nothing": ((200, 0, 0.0), "low", "failed"),
}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    loader_utils.clear_all_loader_caches()
    reset_validation_parsers()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    yield
    loader_utils.clear_all_loader_caches()
    reset_validation_parsers()


def _pipeline_status(reads, hits) -> str:
    return ("confirmed" if hits >= 10 and hits / reads >= 0.5 else
            "uncertain" if hits else "rejected")


def _aggregate(results: Path, entries) -> None:
    """``entries``: {sample: (reads, hits, identity)}, by both methods."""
    folder = results / "validation"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "validation_results.json").write_text(json.dumps({"results": {
        sample: {str(TAXID): {
            "taxid": TAXID, "species": "Francisella tularensis",
            "validation_method": "blast", "kraken_reads": reads,
            "blast_hits": hits, "hit_rate": hits / reads,
            "avg_identity": identity, "avg_coverage": 0.9,
            "validation_status": _pipeline_status(reads, hits),
            "minimap2_mapped": hits, "minimap2_hit_rate": hits / reads,
            "minimap2_identity": identity,
            "minimap2_status": _pipeline_status(reads, hits)}}
        for sample, (reads, hits, identity) in entries.items()}}))


def _minimap2(results: Path, sample, reads, hits, identity) -> None:
    folder = results / "validation" / "minimap2"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sample}_taxid{TAXID}.minimap2_stats.json").write_text(
        json.dumps({
            "sample_id": sample, "taxid": TAXID, "total_reads": reads,
            "mapped_reads": hits, "hit_rate": hits / reads, "avg_mapq": 58.0,
            "avg_identity": identity, "avg_coverage": 0.9,
            "validation_status": _pipeline_status(reads, hits)}))


def _tree(results: Path, source: str, figures) -> None:
    """``figures`` for barcode01, and another share of fewer reads for
    barcode02, from the aggregate, the pairs' own files or both."""
    entries = {"barcode01": figures, "barcode02": (4, 1, 98.0)}
    for sample, (reads, hits, identity) in entries.items():
        if source != "aggregate":
            write_blast_result(results, sample, TAXID, reads, hits,
                               identity=identity)
            _minimap2(results, sample, reads, hits, identity)
    if source != "files":
        _aggregate(results, entries)
    (results / "validation" / "blast").mkdir(parents=True, exist_ok=True)
    backdate(results)


def _page(results: Path, sample: str):
    """{method: status} of the pair on the Validation page."""
    view = gather_validation(
        config={"blast_validation": True}, backend_status={}, sample=sample,
        main_dir=str(results))
    assert view.state == "ok"
    return {r.method_class: r.status for r in view.rows
            if r.taxid == TAXID and r.sample_id == sample}


@pytest.mark.parametrize("sample", ["barcode01", None])
@pytest.mark.parametrize("source", ["aggregate", "files", "both"])
@pytest.mark.parametrize("case", CASES)
def test_the_badge_level_is_the_pages_status(tmp_path, case, source, sample):
    figures, status, level = CASES[case]
    _tree(tmp_path, source, figures)
    page = _page(tmp_path, "barcode01")
    assert page == {"blast": status, "minimap2": status}
    # barcode01 has the most reads checked, so it stands for all samples.
    badge = load_blast_validation_data(str(tmp_path), [], sample)[TAXID]
    assert badge["sample"] == "barcode01"
    assert (badge["status"], badge["minimap2_status"]) == (level, level)
    assert badge["status"] == badge_level(page["blast"])
    reads, hits, _ = figures
    assert (badge["validated_reads"], badge["total_reads"]) == (hits, reads)
    assert (badge["minimap2_validated_reads"],
            badge["minimap2_total_reads"]) == (hits, reads)
    # The legend: green is 80% and more.
    assert level != "validated" or badge["validation_rate"] >= 80


@pytest.mark.parametrize("case", CASES)
def test_a_badge_keeps_its_level_when_the_session_ends(tmp_path, case):
    """The aggregate is written then, from the same checks."""
    _tree(tmp_path, "files", CASES[case][0])
    before = load_blast_validation_data(str(tmp_path), [], "barcode01")
    # A check that confirmed nothing leaves an empty hit file; the parser
    # remembers its results all the same.
    assert get_validation_parser(str(tmp_path))._results_cache is not None
    _aggregate(tmp_path, {"barcode01": CASES[case][0]})
    backdate(tmp_path)
    reset_validation_parsers()
    assert load_blast_validation_data(str(tmp_path), [], "barcode01") == before


def test_minimap2s_level_heeds_the_genome_breadth(tmp_path):
    """60 single reads over 1.5% of the genome: the page says Partial, where
    the stats file says confirmed."""
    _minimap2(tmp_path, "barcode01", 60, 60, 99.0)
    (tmp_path / "validation" / "minimap2"
     / f"barcode01_taxid{TAXID}.paf").write_text("".join("\t".join(map(str, (
         f"r{i}", 500, 0, 500, "+", "NZ_1", 2_000_000, i * 30_000,
         i * 30_000 + 500, 490, 500, 60))) + "\n" for i in range(60)))
    backdate(tmp_path)
    assert _page(tmp_path, "barcode01") == {"minimap2": "partial"}
    badge = load_blast_validation_data(str(tmp_path), [], "barcode01")[TAXID]
    assert (badge["minimap2_status"], badge["status"]) == ("partial", "no_data")


def test_hits_without_the_reads_checked_are_no_share(tmp_path):
    """A hit file alone does not say how many reads were checked. The badge
    took Kraken2's count for it; the page states none (V10)."""
    write_blast_result(tmp_path, "barcode01", TAXID, 100, 90, stats=False)
    backdate(tmp_path)
    assert _page(tmp_path, "barcode01") == {"blast": "low"}
    badge = load_blast_validation_data(str(tmp_path), [], "barcode01")[TAXID]
    assert (badge["status"], badge["validated_reads"], badge["total_reads"],
            badge["validation_rate"]) == ("failed", 90, 0, 0.0)


def test_every_status_of_the_page_has_one_level():
    assert {s: badge_level(s) for s in STATUS_WORDS} == {
        "confirmed": "validated", "partial": "partial", "low": "failed",
        "no_data": "no_data", "failed": "no_data"}
    assert {ValidationResult("s", 1, status=s).status_display
            for s in ValidationStatus} == set(STATUS_WORDS)


def test_the_status_follows_the_numbers_of_the_legend(monkeypatch):
    """One definition: the legend cannot name a limit the rule does not use."""
    def status(validated, identity=98.0):
        return ValidationResult(
            "s", 1, total_reads=100, validated_reads=validated,
            percent_validated=float(validated),
            percent_identity_mean=identity).determine_status().value
    assert [status(n) for n in (80, 79, 50, 49)] == [
        "confirmed", "partial", "partial", "low"]
    assert status(95, 89.9) == "partial"
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 90.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 60.0)
    assert [status(n) for n in (90, 89, 60, 59)] == [
        "confirmed", "partial", "partial", "low"]


def test_a_file_being_written_is_not_remembered(tmp_path):
    """The parser skips it for a second, and nothing on disk changes when that
    second is over."""
    write_blast_result(tmp_path, "barcode01", TAXID, 200, 190)
    loader_utils.check_data_freshness(str(tmp_path))
    assert TAXID not in load_blast_validation_data(str(tmp_path), [])
    real = loader_utils.time.time
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(loader_utils.time, "time", lambda: real() + 5)
        found = load_blast_validation_data(str(tmp_path), [])
    assert found[TAXID]["status"] == "validated"
