"""
Unit tests for core/utils/validation_loaders.py (was 42% covered).

Covers the two public loaders against a synthetic nanometanf aggregate
validation_results.json: the flat list loader (load_validation_data) and the
watchlist-keyed loader (load_blast_validation_data, including status mapping,
watchlist filtering and sample filtering), plus the empty-directory paths.
"""

import json

import pytest

from nanometa_live.core.utils.validation_loaders import (
    load_blast_validation_data,
    load_validation_data,
)

from tests.organism_trees import backdate, write_blast_result

pytestmark = pytest.mark.unit


def _aggregate(results_dir, results):
    vdir = results_dir / "validation"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "validation_results.json").write_text(json.dumps({
        "timestamp": "2026-05-30T00:00:00",
        "validation_method": "blast",
        "results": results,
    }))


@pytest.fixture
def results_dir(tmp_path):
    _aggregate(tmp_path, {
        "barcode01": {
            "562": {
                "species": "Escherichia coli",
                "kraken_reads": 1000,
                "blast_hits": 850,
                "hit_rate": 0.85,
                "avg_identity": 97.0,
                "validation_status": "confirmed",
            }
        }
    })
    return tmp_path


WATCHLIST = [{"taxid": 562, "name": "Escherichia coli"}]


class TestLoadValidationData:
    def test_returns_entries_from_aggregate(self, results_dir):
        rows = load_validation_data(str(results_dir))
        assert isinstance(rows, list)
        assert any(r["taxid"] == 562 for r in rows)

    def test_empty_dir_returns_empty_list(self, tmp_path):
        assert load_validation_data(str(tmp_path)) == []


class TestLoadBlastValidationData:
    def test_maps_aggregate_entry_for_watched_taxid(self, results_dir):
        out = load_blast_validation_data(str(results_dir), WATCHLIST)
        assert 562 in out
        entry = out[562]
        assert entry["total_reads"] == 1000
        assert entry["validated_reads"] == 850
        assert entry["validation_rate"] == pytest.approx(85.0)
        assert entry["status"] == "validated"  # 'confirmed' -> 'validated'

    def test_an_unwatched_taxids_result_is_there(self, results_dir):
        """Its card shows it (V5 of plan 4g); a watched organism without a
        result has none here, as no BLAST folder says BLAST ran."""
        out = load_blast_validation_data(
            str(results_dir), [{"taxid": 9999, "name": "x"}], taxids_are_ncbi=True)
        assert set(out) == {562}

    def test_sample_filter_excludes_other_samples(self, results_dir):
        out = load_blast_validation_data(str(results_dir), WATCHLIST, sample="barcode02")
        assert out == {}

    def test_sample_filter_includes_matching_sample(self, results_dir):
        out = load_blast_validation_data(str(results_dir), WATCHLIST, sample="barcode01")
        assert 562 in out

    def test_no_validation_dir_returns_empty(self, tmp_path):
        assert load_blast_validation_data(str(tmp_path), WATCHLIST) == {}


class TestResultsFromThePairsOwnFiles:
    """No aggregate: every real-time run until its session ends."""

    def test_counts_unique_reads(self, tmp_path):
        write_blast_result(tmp_path, "barcode01", 562, 20, 18)
        tsv = tmp_path / "validation" / "blast" / "barcode01_taxid562.blast.tsv"
        # A second alignment of a read is no second read.
        tsv.write_text(tsv.read_text() * 2)
        backdate(tmp_path)
        out = load_blast_validation_data(str(tmp_path), WATCHLIST)
        assert (out[562]["validated_reads"], out[562]["total_reads"],
                out[562]["status"]) == (18, 20, "validated")

    def test_no_blast_files_for_taxid_reports_no_data(self, tmp_path):
        write_blast_result(tmp_path, "barcode01", 999, 20, 18)
        backdate(tmp_path)
        out = load_blast_validation_data(str(tmp_path), WATCHLIST,
                                         taxids_are_ncbi=True)
        assert out[562]["status"] == "no_data"
        assert out[562]["validated_reads"] == 0
        # On another database 562 may be any organism's node.
        assert 562 not in load_blast_validation_data(str(tmp_path), WATCHLIST)


class TestOnDiskBlastSupplementsAggregate:
    """The sources must supplement per taxid, not short-circuit whole.

    load_blast_validation_data returned the first non-empty tier outright, so
    an aggregate covering only taxid A hid the on-disk blast.tsv for taxid B
    -- the Organisms tab's BLAST badge rendered no_data over a genuine
    confirmation. Audit 2026-08-16, finding L14.
    """

    def test_disk_blast_for_uncovered_taxid_surfaces(self, results_dir):
        # Aggregate covers 562 only; 632 exists solely as an on-disk blast.tsv.
        write_blast_result(results_dir, "barcode01", 632, 10, 7)
        backdate(results_dir)
        out = load_blast_validation_data(str(results_dir), WATCHLIST)
        assert out[562]["validated_reads"] == 850
        assert out[632]["validated_reads"] == 7

    def test_minimap2_only_aggregate_entry_does_not_hide_disk_blast(self, tmp_path):
        """The same pair listed in the aggregate by minimap2 alone blocked the
        on-disk blast.tsv: the badge read "Not Verified" for an organism BLAST
        confirmed (live test 2026-11-24)."""
        _aggregate(tmp_path, {"barcode01": {"562": {
            "validation_method": "minimap2", "kraken_reads": 20,
            "mapped_reads": 19, "hit_rate": 0.95, "avg_identity": 98.0,
            "avg_mapq": 55, "validation_status": "confirmed",
        }}})
        write_blast_result(tmp_path, "barcode01", 562, 20, 18)
        backdate(tmp_path)
        out = load_blast_validation_data(str(tmp_path), WATCHLIST)
        assert (out[562]["validated_reads"], out[562]["status"]) == (
            18, "validated")
        assert (out[562]["minimap2_validated_reads"],
                out[562]["minimap2_status"]) == (19, "validated")


class TestFlextaxdDbTaxidMatch:
    """On a flextaxd/GTDB database a grafted organism's db node taxid differs
    from its NCBI taxid; nanometanf names the BLAST files and keys the kraken
    report by the db taxid, while the watchlist carries the NCBI taxid and the
    organism card looks the result up by the displayed db taxid (bug audit
    2026-11-08, finding 1). The result stands under that taxid alone: 1392
    can be another organism's node there (plan 4g, V12)."""

    # B. anthracis: NCBI 1392, grafted db node 4005020.
    WATCHLIST = [{"taxid": 1392, "name": "Bacillus anthracis",
                  "db_taxid": 4005020}]

    @pytest.fixture(autouse=True)
    def _clear(self):
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        yield
        loader_utils.clear_all_loader_caches()

    def test_the_result_stands_under_the_db_taxid(self, tmp_path):
        write_blast_result(tmp_path, "barcode01", 4005020, 100, 90)
        backdate(tmp_path)
        out = load_blast_validation_data(str(tmp_path), self.WATCHLIST)
        # Found under the db taxid (what the organism card looks up by)...
        assert (out[4005020]["validated_reads"], out[4005020]["total_reads"],
                out[4005020]["status"]) == (90, 100, "validated")
        # ...and not under the NCBI taxid.
        assert 1392 not in out

    def test_ncbi_db_still_matches_by_taxid(self, tmp_path):
        write_blast_result(tmp_path, "barcode01", 562, 100, 1)
        backdate(tmp_path)
        out = load_blast_validation_data(str(tmp_path), WATCHLIST)
        assert (out[562]["validated_reads"], out[562]["total_reads"]) == (1, 100)
