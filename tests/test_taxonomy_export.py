"""The standalone Taxonomy chart file (plan 4c, D6): GET /taxonomy/export.html
and GET /samples/{sample}/taxonomy/export.html."""

import re
from datetime import datetime
from unittest.mock import patch

import pytest

from tests.test_api_taxonomy import (  # noqa: F401 (fixtures and helpers)
    _LOADERS, _build, _get, _install, _isolated, _small)

pytestmark = pytest.mark.unit

FAKE_JS = "/* fake plotly */window.Plotly={newPlot:function(){}};"
FINDER = "nanometa_live.api.taxonomy.find_local_plotly_js"


def _export(client, path, query=""):
    return client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))


def test_the_html_inlines_plotly_and_references_no_cdn(_isolated, monkeypatch,
                                                      tmp_path):
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    with patch(FINDER, return_value=FAKE_JS):
        r = _export(client, "/taxonomy/export.html")
    assert r.status_code == 200
    assert "cdn.plot.ly" not in r.text
    assert "<script src=" not in r.text and "<script src =" not in r.text
    assert FAKE_JS in r.text
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"].startswith("attachment; filename=")
    assert r.headers["content-type"].startswith("text/html")


def test_the_html_draws_the_applied_settings(_isolated, monkeypatch, tmp_path):
    from nanometa_live.app.tabs.taxonomy_render import decorate_figure
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    body = _get(client, "/taxonomy", "view=sunburst&min_reads=banana")
    assert body["view"]["settings"]["view"] == "sunburst"
    with patch(FINDER, return_value=FAKE_JS):
        r = _export(client, "/taxonomy/export.html",
                    "view=sunburst&min_reads=banana")
    assert r.status_code == 200
    assert '"type":"sunburst"' in r.text
    assert '"type":"sankey"' not in r.text
    # the figure is the decorated one: Dash's title and the view's caption
    from nanometa_live.app.tabs.classification_helpers import CHART_TITLE
    assert CHART_TITLE in r.text
    assert body["view"]["caption"].split(" ")[0] in r.text  # "1,000"


def test_no_local_plotly_is_a_404_sentence(_isolated, monkeypatch, tmp_path):
    from nanometa_live.viewmodels.taxonomy_export import NO_LOCAL_PLOTLY
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    with patch(FINDER, return_value=""):
        r = _export(client, "/taxonomy/export.html")
    assert r.status_code == 404
    assert r.json()["detail"] == NO_LOCAL_PLOTLY
    assert NO_LOCAL_PLOTLY == ("No local copy of plotly.js was found, so a "
                               "chart file that opens offline cannot be made.")


def test_a_view_that_is_not_ok_is_a_404_sentence(_isolated, tmp_path):
    client, _hub = _build(str(tmp_path / "nothing" / "results"))
    with patch(FINDER, return_value=FAKE_JS):
        r = _export(client, "/taxonomy/export.html")
    assert r.status_code == 404
    assert r.json()["detail"]


def test_unknown_sample_is_404_and_calls_no_loader(_isolated, tmp_path):
    results, _entries = _small(tmp_path)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    patches = [patch(n) for n in _LOADERS]
    mocks = [p.start() for p in patches]
    try:
        for name in ["nope", "%2e%2e", "a%2Fb", "All%20Samples"]:
            with patch(FINDER, return_value=FAKE_JS):
                r = _export(client, f"/samples/{name}/taxonomy/export.html")
            assert r.status_code == 404, name
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()


def test_the_sample_route_exports_that_sample(_isolated, monkeypatch, tmp_path):
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    with patch(FINDER, return_value=FAKE_JS):
        r = _export(client, "/samples/barcode01/taxonomy/export.html")
    assert r.status_code == 200
    assert "barcode01" in r.headers["content-disposition"]


def test_the_file_name_names_view_and_sample():
    from nanometa_live.viewmodels.taxonomy import (
        normalise_taxonomy_settings)
    from nanometa_live.viewmodels.taxonomy_export import taxonomy_export_name

    class V:
        pass

    now = datetime(2026, 12, 3, 10, 5, 7)
    settings = normalise_taxonomy_settings(
        {"view": "sunburst"}, config=None, n_samples=1, aggregate=True)
    v = V()
    v.settings = settings
    assert taxonomy_export_name(v, None, now) == \
        "taxonomy_sunburst_all_samples_20261203_100507.html"
    assert taxonomy_export_name(v, 'bar/"code 01', now) == \
        "taxonomy_sunburst_barcode 01_20261203_100507.html"
    assert taxonomy_export_name(v, "///", now) == \
        "taxonomy_sunburst_sample_20261203_100507.html"


def _strip_uids(obj):
    if isinstance(obj, dict):
        return {k: _strip_uids(v) for k, v in obj.items() if k != "uid"}
    if isinstance(obj, list):
        return [_strip_uids(v) for v in obj]
    return obj


def test_the_files_figure_equals_the_decorated_view(_isolated, monkeypatch,
                                                    tmp_path):
    import json
    from nanometa_live.app.tabs.taxonomy_render import decorate_figure
    from nanometa_live.viewmodels.taxonomy import (
        gather_taxonomy, normalise_taxonomy_settings)
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, hub = _build(results)
    _get(client, "/taxonomy")
    raw = {"view": "sunburst", "min_reads": "banana", "color": "nope"}
    with patch(FINDER, return_value=FAKE_JS):
        r = _export(client, "/taxonomy/export.html",
                    "view=sunburst&min_reads=banana&color=nope")
    snap = hub.snapshot()
    config = client.app.state.config_service.effective_config(snap.status)
    settings = normalise_taxonomy_settings(
        raw, config=config, n_samples=len(snap.samples), aggregate=True)
    view = gather_taxonomy(config=config, sample=None, main_dir=snap.results_dir,
                           settings=settings, has_output=True,
                           n_samples=len(snap.samples))
    expected = json.loads(decorate_figure(view).to_json())
    m = re.search(r"Plotly\.newPlot\(\s*\"[^\"]+\",\s*(\[.*?\])\s*,\s*(\{.*?\})"
                  r"\s*,\s*\{\"responsive\"", r.text, re.S)
    assert m
    got = {"data": json.loads(m.group(1)), "layout": json.loads(m.group(2))}
    assert _strip_uids(got) == _strip_uids(expected)


def test_one_export_request_is_within_200_ms(_isolated, monkeypatch, tmp_path):
    """Measured with the real plotly bundle (about 4.6 MB). Wall-clock: the
    budget is generous so a loaded machine does not flake it."""
    import time
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    _export(client, "/taxonomy/export.html")  # warm the view memo and bundle
    times = []
    for _ in range(5):
        t = time.perf_counter()
        r = _export(client, "/taxonomy/export.html")
        times.append(time.perf_counter() - t)
        assert r.status_code == 200
    assert max(times) < 1.0, times
    assert sorted(times)[len(times) // 2] < 0.2, times


def test_every_404_of_the_chart_file_carries_nosniff(_isolated, monkeypatch,
                                                     tmp_path):
    """S-M5 of plan 4c's final review: a refusal of the chart file is sent
    with nosniff, as every answer of the export routes is."""
    results, entries = _small(tmp_path)
    _install(monkeypatch, _isolated, entries)
    client, _hub = _build(results)
    _get(client, "/taxonomy")
    with patch(FINDER, return_value=""):
        no_plotly = _export(client, "/taxonomy/export.html")
    with patch(FINDER, return_value=FAKE_JS):
        unknown = _export(client, "/samples/nope/taxonomy/export.html")
    empty, _hub2 = _build(str(tmp_path / "nothing" / "results"))
    with patch(FINDER, return_value=FAKE_JS):
        not_ok = _export(empty, "/taxonomy/export.html")
    with patch(FINDER, return_value=FAKE_JS), patch(
            "nanometa_live.api.taxonomy.standalone_taxonomy_html",
            side_effect=RuntimeError("x")):
        failed = _export(client, "/taxonomy/export.html")
    for answer in (no_plotly, unknown, not_ok, failed):
        assert answer.status_code == 404
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.json()["detail"].endswith(".")
