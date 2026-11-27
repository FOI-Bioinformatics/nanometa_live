import pytest

pytestmark = pytest.mark.unit


def test_lists_real_samples_only(test_datasets):
    from nanometa_live.core.utils.sample_detector import get_available_samples
    from nanometa_live.viewmodels.samples import build_sample_views
    main_dir = str(test_datasets["medium_diversity"])
    views = build_sample_views(main_dir, {})
    expected = [s for s in get_available_samples(main_dir) if s != "All Samples"]
    assert [v.name for v in views] == expected
    assert all(v.has_output for v in views)


def test_declared_negative_control_is_flagged(test_datasets):
    from nanometa_live.viewmodels.samples import build_sample_views
    main_dir = str(test_datasets["medium_diversity"])
    first = build_sample_views(main_dir, {})[0].name
    views = build_sample_views(main_dir, {"negative_control_samples": [first]})
    assert [v.name for v in views if v.negative_control] == [first]


def test_missing_directory_is_an_empty_list(tmp_path):
    from nanometa_live.viewmodels.samples import build_sample_views
    assert build_sample_views(str(tmp_path / "gone"), {}) == []
    assert build_sample_views(None, None) == []


class TestAReportThatCannotBeRead:
    """``has_output`` is true for a sample with a report on disk even when
    that report cannot be read; the count says how many of the sample's
    reports the verdict's load could not use."""

    @pytest.fixture
    def results(self, tmp_path):
        import os
        import shutil
        import time
        from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
        from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

        good = os.path.join(os.path.dirname(__file__), "fixtures",
                            "realtime_attribution", "kraken2",
                            "barcode06.cumulative.kraken2.report.txt")
        kraken = tmp_path / "results" / "kraken2"
        kraken.mkdir(parents=True)
        shutil.copyfile(good, kraken / "barcode01.kraken2.report.txt")
        (kraken / "barcode02.kraken2.report.txt").write_text(
            "this\tis\tnot\na kraken2 report\n" * 5)
        old = time.time() - 30
        for path in kraken.iterdir():
            os.utime(path, (old, old))
        clear_all_loader_caches()
        invalidate_sample_cache()
        yield str(tmp_path / "results")
        clear_all_loader_caches()
        invalidate_sample_cache()

    def test_the_sample_says_how_many(self, results):
        from nanometa_live.viewmodels.samples import build_sample_views
        views = {v.name: v for v in build_sample_views(
            results, {}, unreadable_by_sample={"barcode02": 1})}
        assert views["barcode01"].unreadable_reports == 0
        assert views["barcode02"].unreadable_reports == 1
        assert views["barcode02"].has_output is True

    def test_the_count_comes_from_the_verdict(self, results):
        # The verdict's own load counted the reports; the sample list is
        # handed that count and loads nothing itself.
        from nanometa_live.viewmodels import samples
        from nanometa_live.viewmodels.verdict import gather_verdict
        result = gather_verdict(
            config={"main_dir": results}, status={}, dir_seen=True,
            validation_has_results=False, available_samples=None)
        assert result.unreadable_by_sample == {"barcode02": 1}
        assert not hasattr(samples, "load_kraken_data")

    def test_without_a_count_every_sample_reads_zero(self, results):
        from nanometa_live.viewmodels.samples import build_sample_views
        assert all(v.unreadable_reports == 0
                   for v in build_sample_views(results, {}))

    def test_the_api_model_carries_it(self, results):
        from nanometa_live.api.models import SampleView
        from nanometa_live.viewmodels.samples import build_sample_views
        by_name = {v.name: SampleView.model_validate(v, from_attributes=True)
                   for v in build_sample_views(
                       results, {}, unreadable_by_sample={"barcode02": 1})}
        assert by_name["barcode02"].model_dump()["unreadable_reports"] == 1
        assert SampleView(name="a", display_name="a", has_output=True,
                          negative_control=False).unreadable_reports == 0
