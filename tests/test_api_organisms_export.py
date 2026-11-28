"""GET /organisms/export and GET /samples/{sample}/organisms/export."""

import base64
import io
import re
from unittest.mock import patch

import pandas as pd
import pytest

from tests.test_api_organisms import (  # noqa: F401  (fixtures and builders)
    _build, _isolated, _with_failed_sample, tree_client)

pytestmark = pytest.mark.unit

BASE = "/api/v1/organisms/export"
ONE = "/api/v1/samples/barcode01/organisms/export"
XLSX = ("application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet")


def _dash_rows(rows):
    """The rows Dash's table hands the helper."""
    return [{"name": r.name, "taxid": r.taxid, "rank": r.rank,
             "reads": r.reads, "abundance": round(r.abundance, 2)}
            for r in rows]


def _expected(client, sample, fmt, query, filename=""):
    from nanometa_live.app.tabs.main_tab_helpers import build_organism_export
    from nanometa_live.viewmodels.organisms import (
        normalise_organism_filters, select_organism_rows)
    path = "/api/v1/organisms" if sample is None else \
        f"/api/v1/samples/{sample}/organisms"
    view = client.get(path).json()["view"]
    from nanometa_live.viewmodels import organisms as vm
    hub_snap = client.app.state.hub.snapshot()
    entry = next((s for s in hub_snap.samples if s.name == sample), None)
    real = vm.gather_organisms(
        config=client.app.state.session.effective_config(hub_snap.status),
        sample=sample, main_dir=hub_snap.results_dir,
        has_output=True if entry is None else entry.has_output)
    ranks, minab, top = normalise_organism_filters(
        query.get("ranks"), query.get("min_abundance"), query.get("top"))
    rows = select_organism_rows(real.rows, ranks, minab, top)
    assert view["total_reads"] == real.total_reads
    return build_organism_export(
        _dash_rows(rows), fmt, filename, total_reads=real.total_reads or None,
        sample=sample)


def _strip_clock(text):
    return re.sub(r"Generated: .*", "Generated: X", text)


@pytest.mark.parametrize("sample", [None, "barcode01"])
def test_export_equals_what_dash_downloads(tree_client, sample):
    client, _hub, _ = tree_client
    url = BASE if sample is None else ONE
    query = {"ranks": ["S", "G"], "min_abundance": "0.2", "top": "15"}
    for fmt in ("csv", "txt", "xlsx"):
        r = client.get(url, params={**query, "format": fmt})
        assert r.status_code == 200, r.text
        want = _expected(client, sample, fmt, query)
        disp = r.headers["content-disposition"]
        assert disp == f'attachment; filename="{want["filename"]}"'
        if fmt == "csv":
            assert r.content == want["content"].encode("utf-8")
            assert r.headers["content-type"] == "text/csv; charset=utf-8"
        elif fmt == "txt":
            assert _strip_clock(r.text) == _strip_clock(want["content"])
            assert r.headers["content-type"] == "text/plain; charset=utf-8"
        else:
            assert r.headers["content-type"] == XLSX
            got = pd.read_excel(io.BytesIO(r.content))
            ref = pd.read_excel(io.BytesIO(
                base64.b64decode(want["content"])))
            pd.testing.assert_frame_equal(got, ref)


def test_the_text_report_names_the_sample_and_the_depth(tree_client):
    client, _hub, _ = tree_client
    text = client.get(ONE, params={"format": "txt"}).text
    assert "Sample: barcode01" in text
    assert "Total DNA Sequences: " in text
    assert "not available" not in text


def test_export_applies_the_same_limits_as_the_page(tree_client):
    client, _hub, _ = tree_client
    r = client.get(BASE, params={"format": "csv", "top": "100000",
                                 "ranks": ["S", "bogus"],
                                 "min_abundance": "0"})
    assert r.status_code == 200
    frame = pd.read_csv(io.StringIO(r.text))
    from nanometa_live.viewmodels.organisms import TOP_MAX
    assert len(frame) == TOP_MAX and set(frame["rank"]) == {"S"}
    # non-numeric values are the page's defaults, not 422
    r = client.get(BASE, params={"format": "csv", "top": "many",
                                 "min_abundance": "lots"})
    assert r.status_code == 200
    assert len(pd.read_csv(io.StringIO(r.text))) <= 10
    for bad in ("pdf", "", "CSV"):
        assert client.get(BASE, params={"format": bad}).status_code == 422
    assert client.get(BASE).status_code == 422


@pytest.mark.parametrize("raw", [
    "../../etc/passwd", "a/b\\c", 'x"; rm -rf', "ok\r\nX-Evil: 1",
    "A" * 5000, "", "....", "..", "naïve_Ωmega", "tab\tname", "/", " . "])
def test_filename_is_sanitised(tree_client, raw):
    client, _hub, _ = tree_client
    for fmt in ("csv", "txt", "xlsx"):
        r = client.get(BASE, params={"format": fmt, "filename": raw})
        assert r.status_code == 200
        disp = r.headers["content-disposition"]
        assert "X-Evil" not in r.headers
        m = re.fullmatch(r'attachment; filename="([A-Za-z0-9._ \-]+)"', disp)
        assert m, disp
        name = m.group(1)
        assert "/" not in name and ".." not in name.replace("...", "")
        assert len(name) <= 100 + len("_report.txt")


def test_an_empty_or_dot_name_gives_todays_default(tree_client):
    client, _hub, _ = tree_client
    for raw in ("", "..", " . ", "///", "\r\n"):
        d = client.get(BASE, params={"format": "csv", "filename": raw}
                       ).headers["content-disposition"]
        assert d == 'attachment; filename="organism_results.csv"', raw
    d = client.get(BASE, params={"format": "txt"}).headers[
        "content-disposition"]
    assert d == 'attachment; filename="organism_results_report.txt"'
    d = client.get(BASE, params={"format": "csv", "filename": "run 1_a-b.v2"}
                   ).headers["content-disposition"]
    assert d == 'attachment; filename="run 1_a-b.v2.csv"'


def test_xlsx_falls_back_to_csv_and_says_so(tree_client):
    client, _hub, _ = tree_client
    real = __import__("builtins").__import__

    def no_openpyxl(name, *a, **k):
        if name == "openpyxl":
            raise ImportError(name)
        return real(name, *a, **k)

    with patch("builtins.__import__", side_effect=no_openpyxl):
        r = client.get(BASE, params={"format": "xlsx"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == \
        'attachment; filename="organism_results.csv"'
    assert r.text.startswith("name,taxid,rank,reads,abundance")


def test_export_of_an_unknown_sample_is_404(tree_client):
    client, _hub, _ = tree_client
    with patch("nanometa_live.viewmodels.organisms.load_kraken_data"
               ) as loader:
        r = client.get("/api/v1/samples/nope/organisms/export",
                       params={"format": "csv"})
        assert loader.call_count == 0
    assert r.status_code == 404
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_export_of_a_state_without_rows_is_409_with_the_view_message(
        _isolated, monkeypatch, tmp_path):
    client, _hub = _build(None)
    r = client.get(BASE, params={"format": "csv"})
    assert r.status_code == 409
    from nanometa_live.viewmodels.organisms import NO_RESULTS_MESSAGE
    assert r.json()["detail"] == NO_RESULTS_MESSAGE
    client, _hub = _build(_with_failed_sample(tmp_path / "c"))
    r = client.get("/api/v1/samples/barcode03/organisms/export",
                   params={"format": "txt"})
    assert r.status_code == 409
    from nanometa_live.viewmodels.organisms import NO_OUTPUT_MESSAGE
    assert r.json()["detail"] == NO_OUTPUT_MESSAGE


def test_an_unexpected_failure_is_409_and_logged_once(tree_client, caplog):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=RuntimeError("export boom")), \
            caplog.at_level("WARNING", logger="nanometa_live.api.organisms"):
        for _ in range(3):
            r = client.get(BASE, params={"format": "csv"})
            assert r.status_code == 409
            assert r.json()["detail"] == "export boom"
    assert len([x for x in caplog.records
                if "export boom" in x.getMessage()]) == 1


def test_the_failure_log_set_is_bounded():
    from nanometa_live.api import organisms
    organisms._logged_failures.clear()
    for i in range(500):
        organisms._log_failure(RuntimeError(f"distinct {i}"))
    assert len(organisms._logged_failures) <= 65
