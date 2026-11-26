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
