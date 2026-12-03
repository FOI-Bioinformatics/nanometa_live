"""One containment rule for the Dash exports that write a folder (QC, Taxonomy)."""

import pytest

pytestmark = pytest.mark.unit


def test_inside_the_results_folder_is_allowed(tmp_path):
    from nanometa_live.app.utils.export_dir import export_dir_refusal
    assert export_dir_refusal(str(tmp_path), str(tmp_path)) is None
    assert export_dir_refusal(str(tmp_path), str(tmp_path / "reports")) is None


def test_outside_and_sibling_prefix_are_refused(tmp_path):
    from nanometa_live.app.utils.export_dir import (
        OUTSIDE_RESULTS, export_dir_refusal)
    results = tmp_path / "results"
    results.mkdir()
    assert export_dir_refusal(str(results), str(tmp_path / "elsewhere")) == OUTSIDE_RESULTS
    assert export_dir_refusal(str(results), str(tmp_path / "results2")) == OUTSIDE_RESULTS
    link = tmp_path / "results" / "link"
    link.symlink_to(tmp_path)
    assert export_dir_refusal(str(results), str(link / "x")) == OUTSIDE_RESULTS


def test_no_results_folder_is_refused_with_a_sentence(tmp_path):
    from nanometa_live.app.utils.export_dir import (
        NO_RESULTS_FOLDER, export_dir_refusal)
    assert export_dir_refusal("", str(tmp_path)) == NO_RESULTS_FOLDER
    assert export_dir_refusal(None, str(tmp_path)) == NO_RESULTS_FOLDER


def test_taxonomy_export_with_no_results_folder_writes_nothing(tmp_path):
    from tests.test_dash_refuses_remote_changes import (
        LOOPBACK, _request_from, make_callback_app)
    from nanometa_live.app.tabs import classification_tab
    from tests.dash_test_utils import get_callback_fn
    import plotly.graph_objects as go
    app = make_callback_app(classification_tab.register_classification_callbacks)
    fn = get_callback_fn(app, "notification-trigger.data",
                         input_contains="confirm-classification-export")
    target = tmp_path / "anywhere"
    with _request_from(LOOPBACK):
        r = fn(1, "chart", str(target), go.Figure().to_dict(), {})
    assert r["color"] == "danger"
    assert not target.exists()


def test_qc_export_with_no_results_folder_writes_nothing(tmp_path):
    from nanometa_live.app.tabs.qc_tab import _write_plot_images
    target = tmp_path / "anywhere"
    r = _write_plot_images(lambda *_a: None, str(target), "x", {}, [])
    assert r["color"] == "danger"
    assert not target.exists()
