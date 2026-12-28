"""Attribution falls back to the NCBI taxid only on an NCBI database.

``samples_for_detection`` looks a detection's samples up by its report
taxid (``detected_taxid``) and then by the entry's NCBI ``taxid``. On a
database whose taxids are not NCBI's the second number is some other
organism's report taxid: on a GTDB tree where B. anthracis sits at 4 reads
of "Bacillus_A anthracis" in each of three barcodes and barcode03 also
holds "Gtdbus otherus" at 1392 (40 reads), the ACTION REQUIRED banner and
the alert card named barcode03 with the 40 reads of the other organism.
"""

import os
import time

import pytest

from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    _report_text, world,
)

pytestmark = pytest.mark.unit

PER_SAMPLE = {
    "barcode01": [(4005020, "Bacillus_A anthracis", 4)],
    "barcode02": [(4005020, "Bacillus_A anthracis", 4)],
    "barcode03": [(4005020, "Bacillus_A anthracis", 4),
                  (1392, "Gtdbus otherus", 40)],
}


def _tree(world, profile):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    results = world("grafted", profile)
    kraken = results / "kraken2"
    for path in kraken.iterdir():
        path.unlink()
    old = time.time() - 60
    for sample, rows in PER_SAMPLE.items():
        report = kraken / f"{sample}.kraken2.report.txt"
        report.write_text(_report_text(rows))
        os.utime(report, (old, old))
    for path in (kraken, results):
        os.utime(path, (old, old))
    clear_all_loader_caches()
    invalidate_sample_cache()
    organisms_memo._memo.clear()
    dashboard_helpers._pathogen_check_memo.clear()
    return results


def _verdict_and_panel(results):
    from nanometa_live.viewmodels.alerts import gather_alert_panel
    from nanometa_live.viewmodels.verdict import gather_verdict
    config = {"results_output_directory": str(results),
              "min_reads_for_validation": 10}
    samples = list(PER_SAMPLE)
    result = gather_verdict(
        config=config, status={"running": False, "completed": True},
        dir_seen=True, validation_has_results=False,
        available_samples=samples)
    return result, gather_alert_panel(result, config, samples)


@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_a_colliding_row_is_not_named_on_a_non_ncbi_database(world,
                                                              profile):
    result, panel = _verdict_and_panel(_tree(world, profile))
    assert result.descriptor.state == "ACTION_REQUIRED"
    [hit] = result.dangerous
    assert (hit["name"], hit["reads"], hit["detected_taxid"]) == (
        "Bacillus anthracis", 12, 4005020)
    [attribution] = result.triggering_attribution
    named = set(attribution.samples) | set(
        attribution.below_threshold_samples)
    # The second look names the barcodes that carry B. anthracis (4 reads
    # each); the 40 reads of Gtdbus otherus are no one's.
    assert named == {"barcode01", "barcode02", "barcode03"}
    assert attribution.top_reads == 4
    [card] = panel.cards
    assert card.attribution_taxid == 4005020
    assert sorted((s.sample, s.reads) for s in card.samples) == [
        ("barcode01", 4), ("barcode02", 4), ("barcode03", 4)]


def test_on_an_ncbi_database_the_ncbi_taxid_is_a_report_taxid(world):
    """Where the profile says NCBI, 1392 is B. anthracis: the fallback to
    the NCBI taxid stands, as before."""
    from nanometa_live.core.utils.attribution import (
        resolve_attribution_taxids)
    world("grafted", "ncbi")
    assert resolve_attribution_taxids(
        {"detected_taxid": 4005020, "taxid": 1392}) == [4005020, 1392]


@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_a_detection_without_a_report_taxid_keeps_its_taxid(world, profile):
    """A detection that carries no report taxid has only its taxid; that
    is not a fallback, and it is kept."""
    from nanometa_live.core.utils.attribution import (
        resolve_attribution_taxids)
    world("grafted", profile)
    assert resolve_attribution_taxids({"taxid": 1392}) == [1392]
    assert resolve_attribution_taxids(
        {"detected_taxid": 4005020, "taxid": 1392}) == [4005020]
