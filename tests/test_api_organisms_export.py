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


def _dash_table(frame, ranks, min_abundance, top):
    """The rows Dash's callback hands the export: the filter chain of
    ``update_main_results`` (main_tab.py, "Filter to selected taxonomic
    ranks" to ``.head(top_count)``) and its table construction ("Create
    table data"), copied here as the oracle."""
    filtered_df = frame[frame['rank'].isin(ranks)]
    filtered_df = filtered_df[filtered_df['%'] >= min_abundance]
    filtered_df = filtered_df[filtered_df['taxid'] > 1]
    filtered_df = filtered_df.sort_values(
        'cumul_reads', ascending=False).head(top)
    table_df = pd.DataFrame({
        'name': filtered_df['name'].str.strip(),
        'taxid': filtered_df['taxid'].astype(int),
        'rank': filtered_df['rank'],
        'reads': filtered_df['cumul_reads'].astype(int),
        'abundance': filtered_df['%'].astype(float).round(2)
    })
    return table_df.to_dict('records')


def _expected(client, sample, fmt, query):
    from nanometa_live.app.tabs.main_tab_helpers import build_organism_export
    from nanometa_live.app.utils.callback_helpers import get_classification_stats
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    from nanometa_live.viewmodels.organisms import normalise_organism_filters
    snap = client.app.state.hub.snapshot()
    frame = load_kraken_data(snap.results_dir, sample or "All Samples")
    ranks, minab, top = normalise_organism_filters(
        query.get("ranks"), query.get("min_abundance"), query.get("top"))
    c, u, _ = get_classification_stats(frame)
    return build_organism_export(
        _dash_table(frame, ranks, minab, top), fmt, "", total_reads=c + u or None,
        sample=sample)


def _strip_clock(text):
    return re.sub(r"Generated: .*", "Generated: X", text)


@pytest.mark.parametrize("sample", [None, "barcode01"])
def test_export_equals_what_dash_downloads(tree_client, sample):
    client, _hub, _ = tree_client
    url = BASE if sample is None else ONE
    queries = ({}, {"ranks": ["S", "G"], "min_abundance": "0.2", "top": "14"})
    for query, fmt in [(q, f) for q in queries for f in ("csv", "txt", "xlsx")]:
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
            ref = pd.read_excel(io.BytesIO(base64.b64decode(want["content"])))
            pd.testing.assert_frame_equal(got, ref)


def test_the_export_breaks_a_tie_at_the_cut_by_report_order(tree_client):
    """Rows with equal reads are listed in report order. Today's Dash sort
    (``sort_values`` default quicksort) is unstable, so its choice among
    tied rows is undefined; the view's report-order tie-break is the rule
    both interfaces follow once Dash renders from the view (Task 10).
    Barcode01 with ranks S and G, min_abundance 0.2 and top 15 ends on a
    tie at 40 reads."""
    client, _hub, _ = tree_client
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    r = client.get(ONE, params={"format": "csv", "ranks": ["S", "G"],
                                "min_abundance": "0.2", "top": "15"})
    exported = pd.read_csv(io.StringIO(r.text))
    assert len(exported) == 15
    last = exported.iloc[-1]
    frame = load_kraken_data(client.app.state.hub.snapshot().results_dir,
                             "barcode01")
    tied = frame[frame["rank"].isin(["S", "G"]) & (frame["%"] >= 0.2)
                 & (frame["taxid"] > 1) & (frame["cumul_reads"] == last["reads"])]
    assert len(tied) > 1  # the cut really falls inside a tie
    assert last["taxid"] == tied.iloc[0]["taxid"]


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


@pytest.fixture
def _clean_failure_log():
    from nanometa_live.api import organisms
    organisms._logged_failures.clear()
    yield organisms
    organisms._logged_failures.clear()


def test_the_failure_log_set_is_bounded(_clean_failure_log):
    organisms = _clean_failure_log
    for i in range(500):
        organisms._log_failure(RuntimeError(f"distinct {i}"))
    assert len(organisms._logged_failures) <= 65


def test_an_exception_without_text_is_named_by_its_type(tree_client):
    client, _hub, _ = tree_client
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=KeyError()):
        r = client.get(BASE, params={"format": "csv"})
    assert r.status_code == 409 and r.json()["detail"] == "KeyError"


@pytest.mark.parametrize("url", [BASE, ONE])
@pytest.mark.parametrize("fmt", ["csv", "txt", "xlsx"])
def test_an_empty_selection_is_409_and_the_helper_is_not_called(
        tree_client, caplog, url, fmt):
    client, _hub, _ = tree_client
    from nanometa_live.viewmodels.organisms import NO_ROWS_TO_EXPORT
    with patch("nanometa_live.api.organisms.build_organism_export") as helper, \
            caplog.at_level("WARNING"):
        r = client.get(url, params={"format": fmt, "min_abundance": "100"})
    assert r.status_code == 409
    assert r.json()["detail"] == NO_ROWS_TO_EXPORT
    assert helper.call_count == 0
    assert not [x for x in caplog.records if x.levelname == "WARNING"]


def test_the_no_matches_words_have_one_definition():
    from nanometa_live.viewmodels import organisms as vm
    src = open("nanometa_live/app/tabs/main_tab.py").read()
    assert "No additional organisms found" not in src
    assert vm.NO_MATCHES_TITLE == "No Matches"
    assert vm.NO_MATCHES_MESSAGE.startswith("No additional organisms found")


def test_the_export_routes_declare_their_file_types(tree_client):
    schema = tree_client[0].get("/api/v1/openapi.json").json()
    for path in ("/api/v1/organisms/export",
                 "/api/v1/samples/{sample}/organisms/export"):
        responses = schema["paths"][path]["get"]["responses"]
        assert set(responses["200"]["content"]) == {
            "text/plain", "text/csv", XLSX}
        for code in ("404" if "{sample}" in path else "409", "409", "422"):
            assert responses[code]["description"]


def test_a_species_is_not_summed_with_its_subspecies(_isolated, tmp_path):
    """ORG-43: with species and subspecies selected, each row carries its own
    report figure (a species' reads already hold its subspecies'), nothing
    is added across ranks, and the text report says so."""
    from tests.organism_trees import write_results_tree
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    results = write_results_tree(tmp_path / "s", ["barcode01"], 60, 8, 3,
                                 seed=5, subspecies=12)
    client, hub = _build(results)
    params = {"ranks": ["S", "S1"], "min_abundance": "0", "top": "100"}
    rows = pd.read_csv(io.StringIO(
        client.get(ONE, params={**params, "format": "csv"}).text))
    frame = load_kraken_data(hub.snapshot().results_dir, "barcode01")
    cumul = dict(zip(frame["taxid"].astype(int),
                     frame["cumul_reads"].astype(int)))
    assert set(rows["rank"]) == {"S", "S1"}
    assert {int(t): int(r) for t, r in zip(rows["taxid"], rows["reads"])} \
        == {int(t): cumul[int(t)] for t in rows["taxid"]}
    text = client.get(ONE, params={**params, "format": "txt"}).text
    assert ("a rank's reads include\n    those of the ranks below it"
            in text)
