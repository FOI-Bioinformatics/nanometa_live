"""GET /validation, /samples/{sample}/validation, their CSV exports, and the
per-read detail of one BLAST result with its TSV export (plan 3e Task 4).

Each route reads one ``hub.snapshot()`` and hands its results folder to the
view, so the epoch, the folder, the sample list and the results of one
response agree. A sample name from the URL is looked up in the hub's sample
list before any parser; an unknown one is HTTP 404 with a sentence. A
per-read route finds its taxid among the sample's BLAST results of the
cumulative view before any file is opened. The query arrives as text and is
normalised in Python, never refused with a 422. An unexpected failure, or a
view the response model refuses, is the view's error state, never a 500;
nothing here runs in a hub tick.
"""

import csv
import dataclasses
import importlib
import io
import json
import subprocess
import sys
from pathlib import Path
from typing import get_args
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests import qc_trees
from tests.organism_trees import build_watchlist_manager
from tests.validation.generate_synthetic_data import _blast_tsv_lines
from tests.validation_trees import (
    GTDB_ANTHRACIS, GTDB_ENTRIES, NCBI_ANTHRACIS, SCALE_ORGANISMS,
    SCALE_SAMPLES, config_for, scale_entries, scale_reads_taxid, scale_tree,
    write_failed_tsv, write_gtdb, write_minimap2_only, write_synthetic)

pytestmark = pytest.mark.unit

COMPLETED = {"running": False, "completed": True,
             "pipeline_status": "completed"}
VIEW_MODULE = "nanometa_live.viewmodels.validation"
READS_MODULE = "nanometa_live.viewmodels.validation_reads"
ROUTE_MODULE = "nanometa_live.api.validation"
SAMPLES = ("barcode01", "barcode02", "barcode03", "barcode04", "barcode05")


class Backend:
    def __init__(self):
        self.status = dict(COMPLETED)
        self.config = None

    def get_status(self):
        return dict(self.status)


def _build(results=None, method="both", **extra):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    boot = config_for(results, method, **extra) if results else dict(extra)
    session = ConfigService(boot or None, backend=backend)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub)), hub


def _clear():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.watchlist import watchlist_manager as wm
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
    _clear()
    yield wm
    _clear()


def _with_samples(results, samples=("barcode01",)):
    """Kraken2 reports for ``samples``, so that the hub lists them."""
    for sample in samples:
        qc_trees.write_kreport(str(results), sample, 900, 100)
    qc_trees.backdate(str(results))
    return str(results)


def _synthetic(tmp_path, name="synthetic"):
    results = tmp_path / name / "results"
    write_synthetic(results)  # writes barcode01..05's Kraken2 reports
    return str(results)


def _get(client, path, query=""):
    r = client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))
    assert r.status_code == 200, (path, query, r.status_code, r.text)
    return r.json()


def _expected(client, hub, sample, *, view_mode="cumulative", batch=None):
    """What a page route must answer: the view model of
    ``gather_validation`` on the snapshot's folder."""
    from nanometa_live.api.models import ValidationViewModel
    from nanometa_live.viewmodels.validation import gather_validation
    snap = hub.snapshot()
    view = gather_validation(
        config=client.app.state.config_service.effective_config(snap.status),
        backend_status=snap.status, sample=sample, main_dir=snap.results_dir,
        view_mode=view_mode, batch=batch)
    return ValidationViewModel.from_view(view).model_dump(mode="json")


def _keys(view):
    return [r["key"] for r in view["rows"]]


#: T4-a: the fields of a result the page draws: its texts, and the numbers
#: it sorts or draws by.
API_ROW_FIELDS = {
    "key", "sample_id", "taxid", "species", "method", "status", "status_rank",
    "badge", "explanation", "total_reads", "validated_reads", "reads_text",
    "percent_validated", "percent_validated_text", "identity_mean",
    "identity_min", "identity_max", "identity_text", "identity_range_text",
    "alignment_length_mean", "alignment_length_mean_text", "read_alignment",
    "read_alignment_text",
    "reference_accession", "reference_length", "detail_text",
    "identity_below_reference"}


# --------------------------------------------------------------------------- #
# The page states, through both routes
# --------------------------------------------------------------------------- #

def test_both_routes_are_the_views_of_gather_validation(_isolated, tmp_path):
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    allv = _get(client, "/validation")
    one = _get(client, "/samples/barcode01/validation")
    snap = hub.snapshot()
    for body in (allv, one):
        assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
        assert body["view"]["state"] == "ok"
        assert body["view"]["blast_state"] == "results"
        assert "store" not in body["view"]["rows"][0]
    assert allv["view"] == _expected(client, hub, None)
    assert one["view"] == _expected(client, hub, "barcode01")
    assert (allv["view"]["sample"], one["view"]["sample"]) == (
        "All Samples", "barcode01")
    assert _keys(one["view"]) == ["barcode01|1773|blast",
                                  "barcode01|1280|blast"]
    assert allv["view"]["batch"]["available"] is True
    assert allv["view"]["batch"]["options"] == [
        {"label": "Batch 2", "value": "2"}, {"label": "Batch 1", "value": "1"}]


def test_the_response_holds_only_the_blast_rows_the_page_draws(_isolated,
                                                              tmp_path):
    """T4-a: no minimap2-class row is sent (plan 3f adds a coverage
    route), each row carries ``API_ROW_FIELDS`` only, and the minimap2
    summary's counts still come with the view."""
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    snap = hub.snapshot()
    view = vv.gather_validation(
        config=client.app.state.config_service.effective_config(snap.status),
        backend_status=snap.status, sample=None, main_dir=results)
    body = _get(client, "/validation")["view"]
    assert _keys(body) == [r.key for r in view.rows
                           if r.method_class == "blast"]
    assert not any(k.endswith("|minimap2") for k in _keys(body))
    assert all(set(r) == API_ROW_FIELDS for r in body["rows"])
    assert (body["minimap2"]["checks"], body["minimap2"]["confirmed"]) == (
        view.minimap2.checks, view.minimap2.confirmed)
    assert body["minimap2"]["checks"] > 0


def test_the_batch_view_is_applied_and_stated(_isolated, tmp_path):
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    for path, sample in (("/validation", None),
                         ("/samples/barcode01/validation", "barcode01")):
        v = _get(client, path, "view=batch&batch=1")["view"]
        assert (v["batch"]["mode"], v["batch"]["batch"]) == ("batch", "1")
        assert v == _expected(client, hub, sample, view_mode="batch",
                              batch="1")


def test_a_sample_without_results_is_stated_as_such(_isolated, tmp_path):
    """Review Focus 2: barcode04 has none while others have seven."""
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    v = _get(client, "/samples/barcode04/validation")["view"]
    assert (v["state"], v["blast_state"], v["rows"]) == (
        "ok", "sample_without_results", [])
    assert v["blast_message"] == vv.sample_without_results_text(
        "barcode04", 7)


def test_blast_not_run_is_a_state(_isolated, tmp_path):
    from nanometa_live.viewmodels import validation as vv
    results = tmp_path / "mm2" / "results"
    write_minimap2_only(results)
    results = _with_samples(results)
    client, _hub = _build(results, "minimap2")
    for path in ("/validation", "/samples/barcode01/validation"):
        v = _get(client, path)["view"]
        assert (v["state"], v["blast_state"], v["blast_title"]) == (
            "ok", "not_run", vv.BLAST_NOT_RUN_TITLE), path


def test_diagnoses_are_states(_isolated, tmp_path):
    """Validation disabled, a missing results folder, nothing to validate:
    each is a diagnosis, not an HTTP error."""
    results = _with_samples(tmp_path / "empty" / "results")
    client, _hub = _build(results, blast_validation=False)
    for path in ("/validation", "/samples/barcode01/validation"):
        v = _get(client, path)["view"]
        assert (v["state"], v["diagnosis"]["code"],
                v["diagnosis"]["title"]) == (
            "diagnostic", "disabled", "Validation Disabled"), path
    client, _hub = _build(results)
    v = _get(client, "/samples/barcode01/validation")["view"]
    assert (v["state"], v["diagnosis"]["code"]) == ("diagnostic",
                                                    "no_species")
    client, _hub = _build(str(tmp_path / "never" / "results"))
    v = _get(client, "/validation")["view"]
    assert (v["state"], v["diagnosis"]["code"]) == ("diagnostic",
                                                    "no_results_dir")
    client, _hub = _build(None)
    v = _get(client, "/validation")["view"]
    assert (v["state"], v["diagnosis"]["code"]) == ("diagnostic", "no_config")


def test_a_parser_failure_is_the_error_state_on_both_routes(_isolated,
                                                            tmp_path):
    from nanometa_live.viewmodels import validation as vv

    class Broken:
        def get_validation_results(self, **kwargs):
            raise RuntimeError("disk gone")

    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    with patch(f"{VIEW_MODULE}.get_validation_parser",
               lambda main_dir: Broken()):
        for path, sample in (("/validation", "All Samples"),
                             ("/samples/barcode01/validation", "barcode01")):
            v = _get(client, path)["view"]
            assert (v["state"], v["message"], v["sample"], v["rows"]) == (
                "error", vv.ERROR_PREFIX + "RuntimeError.", sample, []), path


def test_an_unexpected_failure_is_the_error_state(_isolated, tmp_path):
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    with patch(f"{ROUTE_MODULE}.gather_validation",
               side_effect=RuntimeError("boom")):
        for path, sample in (("/validation", "All Samples"),
                             ("/samples/barcode01/validation", "barcode01")):
            body = _get(client, path)
            assert body["results_dir"] == results
            v = body["view"]
            assert (v["state"], v["message"], v["sample"]) == (
                "error", vv.ERROR_PREFIX + "RuntimeError.", sample)
        r = client.get("/api/v1/samples/barcode01/validation/1773/reads")
        assert r.status_code == 200
        reads = r.json()["reads"]
        assert (reads["state"], reads["message"]) == (
            "error", vv.ERROR_PREFIX + "RuntimeError.")
        assert client.get(
            "/api/v1/samples/nope/validation").status_code == 404


# --------------------------------------------------------------------------- #
# The per-read detail
# --------------------------------------------------------------------------- #

def _expected_reads(client, hub, sample, taxid, offset=0):
    from nanometa_live.api.models import ValidationReadsViewModel
    from nanometa_live.viewmodels.validation import gather_validation
    from nanometa_live.viewmodels.validation_reads import (
        coverage_row_for, gather_reads)
    snap = hub.snapshot()
    view = gather_validation(
        config=client.app.state.config_service.effective_config(snap.status),
        backend_status=snap.status, sample=sample, main_dir=snap.results_dir)
    row = next(r for r in view.rows if r.method_class == "blast"
               and r.taxid == taxid)
    reads = gather_reads(row=row, main_dir=snap.results_dir, offset=offset,
                         breadth_from=coverage_row_for(view.rows, row))
    return ValidationReadsViewModel.from_view(reads).model_dump(mode="json")


def test_the_reads_route_is_the_view_of_gather_reads(_isolated, tmp_path):
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    body = _get(client, "/samples/barcode01/validation/1773/reads",
                "offset=50")
    assert (body["epoch"], body["results_dir"]) == (hub.snapshot().epoch,
                                                    results)
    reads = body["reads"]
    assert reads == _expected_reads(client, hub, "barcode01", 1773, 50)
    assert (reads["state"], reads["key"]) == ("ok", "barcode01|1773|blast")
    assert reads["total_reads"] == 3200
    assert (reads["page"]["offset"], len(reads["page"]["rows"])) == (50, 50)
    assert [len(h["edges"]) - len(h["counts"])
            for h in reads["histograms"]] == [1, 1, 1]
    # barcode05/263's BLAST result has no breadth of its own; the coverage
    # row of the same pair lends its measured one (T3-d).
    amplicon = _get(client, "/samples/barcode05/validation/263/reads")["reads"]
    assert amplicon == _expected_reads(client, hub, "barcode05", 263)
    assert any("measured by minimap2" in r
               for r in amplicon["confidence_reasons"])


def test_reads_states_are_data_not_errors(_isolated, tmp_path):
    """barcode03/562 is a BLAST result without a TSV on disk (no_reads); a
    TSV that fails to parse is the error state."""
    from nanometa_live.viewmodels import validation_reads as vr
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    reads = _get(client, "/samples/barcode03/validation/562/reads")["reads"]
    assert (reads["state"], reads["message"]) == ("no_reads",
                                                  vr.NO_READS_MESSAGE)
    failed = tmp_path / "failed" / "results"
    write_failed_tsv(failed)
    client, _hub = _build(_with_samples(failed))
    reads = _get(client, "/samples/barcode01/validation/562/reads")["reads"]
    assert (reads["state"], reads["message"]) == (
        "error", vr.ERROR_PREFIX + vr.UNPARSED_REASON)


def test_the_reads_route_accepts_the_database_taxid(_isolated, monkeypatch,
                                                    tmp_path):
    """Review Focus 3: on a flextaxd/GTDB build the result is keyed by the
    database taxid 4005020, which the route accepts, labelled with its own
    entry's name."""
    monkeypatch.setattr(_isolated, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    results = tmp_path / "gtdb" / "results"
    write_gtdb(results)
    client, hub = _build(_with_samples(results))
    body = _get(client, f"/samples/barcode01/validation/{GTDB_ANTHRACIS}/reads")
    reads = body["reads"]
    assert (reads["state"], reads["key"], reads["species"]) == (
        "ok", f"barcode01|{GTDB_ANTHRACIS}|blast", "Bacillus anthracis")
    assert reads == _expected_reads(client, hub, "barcode01", GTDB_ANTHRACIS)
    other = _get(client,
                 f"/samples/barcode01/validation/{NCBI_ANTHRACIS}/reads")
    assert other["reads"]["species"] != "Bacillus anthracis"
    r = client.get(
        f"/api/v1/samples/barcode01/validation/{GTDB_ANTHRACIS}/reads/export")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == (
        f'attachment; filename="barcode01_taxid{GTDB_ANTHRACIS}'
        '_per_read.tsv"')


def _batch_only(tmp_path):
    """The synthetic tree with barcode02/562 present only in batch 1."""
    results = _synthetic(tmp_path)
    batch = Path(results) / "validation" / "blast" / "batch"
    (batch / "barcode02_taxid562_1.blast.tsv").write_text(
        "\n".join(_blast_tsv_lines(40, 97.0, seed=3)) + "\n")
    qc_trees.backdate(results)
    return results


def test_the_reads_routes_take_the_pages_view_and_batch(_isolated, tmp_path):
    """T4-d, T4-e: a result present only in batch 1 is not in the cumulative
    view (404) and is found in the single-batch view. The per-read detail
    describes the run so far, whose file does not hold it yet: no_reads
    with that sentence, the batch row's key and the horizon note; the
    export says the same."""
    from nanometa_live.viewmodels import validation_reads as vr
    results = _batch_only(tmp_path)
    client, _hub = _build(results)
    base = "/api/v1/samples/barcode02/validation/562/reads"
    for suffix in ("", "/export"):
        assert client.get(base + suffix).status_code == 404, suffix
        r = client.get(base + suffix + "?view=batch&batch=1")
        assert r.status_code == 200, (suffix, r.text)
    reads = client.get(base + "?view=batch&batch=1").json()["reads"]
    assert (reads["key"], reads["state"], reads["message"],
            reads["horizon_note"]) == (
        "barcode02|562|blast", vr.STATE_NO_READS,
        vr.NOT_IN_RUN_SO_FAR_MESSAGE, vr.RUN_SO_FAR_NOTE)
    assert vr.NOT_IN_RUN_SO_FAR_MESSAGE == (
        "The per-read detail reads the run-so-far BLAST file, which does not "
        "hold this result yet.")
    assert vr.RUN_SO_FAR_NOTE == "Per-read detail: run so far, not this batch."
    tsv = client.get(base + "/export?view=batch&batch=1").text.splitlines()
    assert tsv == ["state\tmessage",
                   f"{vr.STATE_NO_READS}\t{vr.NOT_IN_RUN_SO_FAR_MESSAGE}"]


def test_in_the_batch_view_the_detail_is_the_run_so_far(_isolated, tmp_path):
    """T4-e: a result in both views opens, from the batch view, with the
    cumulative row's file, identity, breadth and read count (the cumulative
    detail, page for page) and the horizon note; the cumulative view has no
    note. The export is the cumulative export."""
    results = _batch_only(tmp_path)
    client, hub = _build(results)
    path = "/api/v1/samples/barcode01/validation/1773/reads"
    cumulative = client.get(path + "?offset=50").json()["reads"]
    batch = client.get(path + "?view=batch&batch=1&offset=50").json()["reads"]
    assert cumulative["horizon_note"] is None
    assert cumulative == _expected_reads(client, hub, "barcode01", 1773, 50)
    assert batch == {**cumulative,
                     "horizon_note": "Per-read detail: run so far, not this "
                                     "batch."}
    assert client.get(path + "/export?view=batch&batch=1").text == \
        client.get(path + "/export").text


def test_the_state_table_is_a_public_name():
    from nanometa_live.viewmodels import validation_reads as vr
    assert vr.state_tsv("no_reads", "none").splitlines() == [
        "state\tmessage", "no_reads\tnone"]
    assert not hasattr(vr, "_state_tsv")


_READ_FILE_CALLS = [
    f"{READS_MODULE}.parse_blast_per_read",
    f"{READS_MODULE}.blast_tsv_path",
    f"{READS_MODULE}._check_readable",
    f"{READS_MODULE}.gather_reads",
    f"{READS_MODULE}.reads_tsv",
]


def test_a_taxid_not_in_the_samples_results_is_404_and_opens_no_file(
        _isolated, tmp_path):
    """A taxid of another sample (263 is barcode05's), a minimap2-only one
    (1639 of barcode02), one nobody has, a number that is not a number and
    an over-long number: 404 with a sentence, no TSV looked up or opened."""
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    _get(client, "/samples/barcode01/validation")  # the view is memoised
    cases = [("barcode01", "263"), ("barcode02", "1639"),
             ("barcode01", "999"), ("barcode01", "abc"),
             ("barcode01", "1773.0"), ("barcode01", "-1773"),
             ("barcode01", "%201773"), ("barcode01", "9" * 40),
             ("barcode04", "1773")]
    patches = [patch(n) for n in _READ_FILE_CALLS]
    mocks = [p.start() for p in patches]
    try:
        for sample, taxid in cases:
            for suffix in ("reads", "reads/export"):
                r = client.get(f"/api/v1/samples/{sample}/validation/"
                               f"{taxid}/{suffix}")
                assert r.status_code == 404, (sample, taxid, suffix, r.text)
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/barcode01/validation/abc/reads")
    assert r.json()["detail"] == (
        'No BLAST result for taxid "abc" in sample "barcode01" in the '
        "current results.")


# --------------------------------------------------------------------------- #
# Queries, the sample gate, one snapshot per response, the tick
# --------------------------------------------------------------------------- #

#: Query strings a hand-edited or stale URL may carry, with what is applied
#: on the synthetic tree (batches "2" and "1").
MALFORMED = [
    ("view=sideways", ("cumulative", None)),
    ("view=batch&view=batch", ("cumulative", None)),
    ("view=batch&batch=99", ("batch", "2")),
    ("view=batch&batch=1&batch=2", ("batch", "2")),
    ("view=batch&batch=", ("batch", "2")),
    ("view=BATCH&batch=1", ("cumulative", None)),
    ("batch=1", ("cumulative", None)),
    ("view=%ff%fe&%ff=1&batch=%00", ("cumulative", None)),
    ("unknown=1&view=batch&batch=1", ("batch", "1")),
]


@pytest.mark.parametrize("query, applied", MALFORMED,
                         ids=[q for q, _ in MALFORMED])
def test_a_malformed_query_is_never_an_error(_isolated, tmp_path, query,
                                             applied):
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    for path in ("/validation", "/samples/barcode01/validation",
                 "/validation/export", "/samples/barcode01/validation/export"):
        r = client.get(f"/api/v1{path}?{query}")
        assert r.status_code == 200, (path, query, r.text)
        if "export" not in path:
            v = r.json()["view"]
            assert v["state"] == "ok", (path, query, v["message"])
            assert (v["batch"]["mode"], v["batch"]["batch"]) == applied


@pytest.mark.parametrize("offset, applied", [
    ("-5", 0), ("abc", 0), ("", 0), ("1e3", 0), ("99999999999999999999", None),
    ("100", 100), ("50&offset=100", 0)])
def test_a_malformed_offset_is_never_an_error(_isolated, tmp_path, offset,
                                              applied):
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    r = client.get(f"/api/v1/samples/barcode01/validation/1773/reads"
                   f"?offset={offset}")
    assert r.status_code == 200, (offset, r.text)
    page = r.json()["reads"]["page"]
    if applied is None:  # one past the table: an empty page
        assert page["rows"] == []
    else:
        assert page["offset"] == applied


_PARSERS = [
    f"{ROUTE_MODULE}.gather_validation",
    f"{READS_MODULE}.gather_reads",
    f"{READS_MODULE}.reads_tsv",
    f"{VIEW_MODULE}._build_view",
    f"{VIEW_MODULE}.get_validation_parser",
    f"{VIEW_MODULE}.enumerate_batch_ids",
    f"{READS_MODULE}.parse_blast_per_read",
]


def test_unknown_sample_is_404_and_calls_no_parser(_isolated, tmp_path):
    results = _synthetic(tmp_path)
    other = str(tmp_path / "old" / "results")
    qc_trees.write_kreport(other, "elsewhere", 10, 1)
    client, _hub = _build(results)
    _get(client, "/validation")  # the hub has ticked; its sample list is known
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples",
             "elsewhere", "BARCODE01", "barcode01%2F..%2Fbarcode02"]
    suffixes = ["validation", "validation/export", "validation/1773/reads",
                "validation/1773/reads/export"]
    patches = [patch(n) for n in _PARSERS]
    mocks = [p.start() for p in patches]
    try:
        for name in names:
            for suffix in suffixes:
                r = client.get(f"/api/v1/samples/{name}/{suffix}?view=batch")
                assert r.status_code == 404, (name, suffix)
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/nope/validation")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_one_snapshot_per_response(_isolated, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick:
    every route answers with A's folder, epoch and results, and a sample
    that exists only in B is 404."""
    a = _synthetic(tmp_path, "a")
    b = tmp_path / "b" / "results"
    write_gtdb(b)
    b = _with_samples(b, ("onlyb",))
    client, _hub = _build(a)
    session = client.app.state.config_service
    paths = ["/validation", "/samples/barcode01/validation",
             "/samples/barcode01/validation/1773/reads"]
    before = {p: _get(client, p) for p in paths}
    exports = {p: client.get(f"/api/v1{p}").text for p in (
        "/validation/export",
        "/samples/barcode01/validation/1773/reads/export")}
    assert before["/validation"]["results_dir"] == a
    session.adopt_launch(config_for(b))
    assert {p: _get(client, p) for p in paths} == before
    assert {p: client.get(f"/api/v1{p}").text for p in exports} == exports
    assert client.get("/api/v1/samples/onlyb/validation").status_code == 404


def test_routes_add_nothing_to_the_tick(_isolated, tmp_path):
    """A real tick over a tree with validation results calls none of the
    routes' builders. Recording mocks: the hub catches Exception, so a
    patch that raises could not fail this test."""
    results = _synthetic(tmp_path)
    _client, hub = _build(results)
    names = [
        f"{ROUTE_MODULE}.gather_validation",
        f"{ROUTE_MODULE}.normalise_validation_query",
        f"{VIEW_MODULE}.gather_validation",
        f"{VIEW_MODULE}._build_view",
        f"{VIEW_MODULE}.get_validation_parser",
        f"{VIEW_MODULE}.enumerate_batch_ids",
        f"{READS_MODULE}.gather_reads",
        f"{READS_MODULE}.parse_blast_per_read",
    ]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        hub.tick()
        assert hub.snapshot().samples
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


def test_the_hub_module_does_not_import_the_validation_routes():
    code = ("import sys, nanometa_live.api.hub; "
            "print('nanometa_live.api.validation' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["False"]


def test_a_memo_hit_does_bounded_work(_isolated, tmp_path):
    """After one request, the same request is a memo hit: no view build, no
    parser, no report or TSV parse, no file opened; the same holds for a
    reads page of a file already parsed."""
    from scripts.perf.instrument import count_syscalls
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    for path in ("/samples/barcode01/validation?view=batch&batch=1",
                 "/samples/barcode01/validation/1773/reads?offset=50"):
        first = client.get(f"/api/v1{path}")
        assert first.status_code == 200
        assert loader_utils._freshness_epoch > 0  # the memo is in use
        with patch(f"{VIEW_MODULE}._build_view", wraps=vv._build_view) as build, \
                patch(f"{VIEW_MODULE}.get_validation_parser",
                      wraps=vv.get_validation_parser) as parser, \
                patch(f"{READS_MODULE}.parse_blast_per_read",
                      wraps=vr.parse_blast_per_read) as per_read, \
                count_syscalls() as counted:
            second = client.get(f"/api/v1{path}")
        assert second.status_code == 200
        assert second.json() == first.json()
        assert (build.call_count, parser.call_count,
                per_read.call_count) == (0, 0, 0), path
        counts = counted.as_dict()
        assert counts["pandas.read_csv"] == 0, (path, counts)
        assert counts["builtins.open"] == 0, (path, counts)


def test_a_memo_hit_builds_no_response_model(_isolated, tmp_path):
    """T4-b: the second request for a memoised view is served from the bytes
    kept with it; no response model is built and the body is the same."""
    from nanometa_live.api.models import ValidationViewModel
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    for path in ("/validation", "/samples/barcode01/validation?view=batch"):
        first = client.get(f"/api/v1{path}")
        with patch.object(ValidationViewModel, "from_view",
                          wraps=ValidationViewModel.from_view) as built:
            second = client.get(f"/api/v1{path}")
        assert built.call_count == 0, path
        assert second.content == first.content
        assert second.json()["view"]["state"] == "ok"


def test_the_kept_bytes_go_with_their_view(_isolated, monkeypatch, tmp_path):
    """A view not kept by the memo (a diagnosis; epoch 0) is serialised on
    each request; a new loader epoch, or a reset, drops the kept bytes."""
    from nanometa_live.api.models import ValidationViewModel
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, _hub = _build(results, blast_validation=False)

    def builds(path, n=2):
        with patch.object(ValidationViewModel, "from_view",
                          wraps=ValidationViewModel.from_view) as built:
            for _ in range(n):
                assert client.get(f"/api/v1{path}").status_code == 200
        return built.call_count

    assert builds("/validation") == 2          # a diagnosis is not kept
    assert not vv._payload_memo
    client, _hub = _build(results)
    assert builds("/validation") == 1
    assert len(vv._payload_memo) == 1
    monkeypatch.setattr(loader_utils, "_freshness_epoch",
                        loader_utils._freshness_epoch + 1)
    assert builds("/validation", 1) == 1       # a new epoch: a new view
    assert len(vv._payload_memo) == 1          # the old view's bytes gone
    clear_all_loader_caches()
    assert not vv._payload_memo


def test_kept_bytes_are_served_only_for_the_view_they_were_built_from(
        _isolated, monkeypatch, tmp_path):
    """T4-f(a): a view evicted from the memo and rebuilt under the same key
    within one epoch is a new object; the bytes of the old one are not
    served for it."""
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    first = _get(client, "/validation")
    epoch = loader_utils._freshness_epoch
    assert epoch > 0 and len(vv._payload_memo) == 1
    vv._view_memo.clear()                  # evicted; the bytes still held
    real = vv._build_view

    def rebuilt(*args):
        view, keep = real(*args)
        return dataclasses.replace(view, scope_text="rebuilt"), keep

    with patch.object(vv, "_build_view", rebuilt):
        second = _get(client, "/validation")
    assert loader_utils._freshness_epoch == epoch
    assert first["view"]["scope_text"] != "rebuilt"
    assert second["view"]["scope_text"] == "rebuilt"


def test_a_view_that_cannot_be_serialised_is_the_error_state(_isolated,
                                                            tmp_path):
    """A view the response model refuses (a state or a status outside the
    literal) is answered with the error state and ``SERIALISE_FAILED``,
    never a 500; the same for the per-read detail."""
    from nanometa_live.api.validation import SERIALISE_FAILED
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    good = vv.gather_validation(config=config_for(results), backend_status={},
                                sample="barcode01", main_dir=results)
    weird_row = dataclasses.replace(good.rows[0], status="weird")
    for weird in (dataclasses.replace(good, state="weird"),
                  dataclasses.replace(good, rows=(weird_row,))):
        with patch(f"{ROUTE_MODULE}.gather_validation", return_value=weird):
            for path, sample in (("/validation", "All Samples"),
                                 ("/samples/barcode01/validation",
                                  "barcode01")):
                v = _get(client, path)["view"]
                assert (v["state"], v["message"], v["sample"], v["rows"]) == (
                    "error", vv.ERROR_PREFIX + SERIALISE_FAILED, sample,
                    []), path
    reads = vr.gather_reads(row=good.rows[0], main_dir=results)
    with patch(f"{READS_MODULE}.gather_reads",
               return_value=dataclasses.replace(reads, state="weird")):
        r = _get(client, "/samples/barcode01/validation/1773/reads")["reads"]
    assert (r["state"], r["message"]) == (
        "error", vr.ERROR_PREFIX + SERIALISE_FAILED)


def test_the_same_failure_is_logged_once(_isolated, tmp_path, caplog):
    """Three requests that fail the same way give one WARNING, whether the
    route caught the failure or the view did; a new message gives a second
    one."""
    results = _synthetic(tmp_path)
    client, _hub = _build(results)

    def broken(text):
        class Broken:
            def get_validation_results(self, **kwargs):
                raise RuntimeError(text)
        return lambda main_dir: Broken()

    cases = ((f"{ROUTE_MODULE}.gather_validation", "route",
              lambda text: {"side_effect": RuntimeError(text)}),
             (f"{VIEW_MODULE}.get_validation_parser", "parser",
              lambda text: {"new": broken(text)}))
    for target, where, how in cases:
        for message in ("first", "second"):
            text = f"{message} {where} failure"
            caplog.clear()
            with patch(target, **how(text)), \
                    caplog.at_level("WARNING", logger="nanometa_live"):
                for _ in range(3):
                    for path in ("/validation",
                                 "/samples/barcode01/validation"):
                        r = client.get(f"/api/v1{path}")
                        assert r.status_code == 200
                        assert r.json()["view"]["state"] == "error"
            warnings = [x for x in caplog.records
                        if x.levelname == "WARNING" and text in x.getMessage()]
            assert len(warnings) == 1, (target, message,
                                        [x.getMessage() for x in caplog.records])


# --------------------------------------------------------------------------- #
# The exports
# --------------------------------------------------------------------------- #

def test_the_read_selector_groups_are_dashs(_isolated, tmp_path):
    """T4-f(b): the per-read selector's sample headers and counts come from
    Python, in Dash's words and order (distinct organisms among a sample's
    BLAST results, samples in the order of the results)."""
    from nanometa_live.app.tabs.validation_render import detail_options
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    snap = hub.snapshot()
    for path, sample in (("/validation", None),
                         ("/samples/barcode01/validation", "barcode01")):
        groups = _get(client, path)["view"]["read_groups"]
        view = vv.gather_validation(
            config=client.app.state.config_service.effective_config(snap.status),
            backend_status=snap.status, sample=sample, main_dir=results)
        options, _value = detail_options(view, None)
        assert [g["header"] for g in groups] == [
            o["label"] for o in options if o.get("disabled")]
    groups = _get(client, "/validation")["view"]["read_groups"]
    assert groups == [
        {"sample": "barcode01", "count": 2,
         "header": "-- barcode01 (2 species) --", "label": "barcode01 (2 species)"},
        {"sample": "barcode03", "count": 1,
         "header": "-- barcode03 (1 species) --", "label": "barcode03 (1 species)"},
        {"sample": "barcode05", "count": 1,
         "header": "-- barcode05 (1 species) --", "label": "barcode05 (1 species)"}]


def test_decimals_travel_with_their_text(_isolated, tmp_path):
    """T4-f(c): the mean alignment length of a row, and the identity,
    bitscore, E-value and query coverage of each read and the mean identity
    of each subject, are sent with the text the page shows."""
    from nanometa_live.viewmodels import validation_reads as vr
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    rows = _get(client, "/samples/barcode01/validation")["view"]["rows"]
    for r in rows:
        assert r["alignment_length_mean_text"] == (
            "--" if r["alignment_length_mean"] is None
            else f"{r['alignment_length_mean']:.0f}")
    reads = _get(client, "/samples/barcode01/validation/1773/reads")["reads"]
    for row in reads["page"]["rows"]:
        assert row["pident_text"] == f"{row['pident']:.1f}"
        assert row["bitscore_text"] == f"{row['bitscore']:.1f}"
        assert row["qcovs_text"] == f"{row['qcovs']:.1f}"
        assert row["evalue_text"] == vr.evalue_text(row["evalue"])
    for subject in reads["top_subjects"]:
        assert subject["mean_pident_text"] == f"{subject['mean_pident']:.1f}"


@pytest.mark.parametrize("value, text", [
    (None, "--"), (0.0, "0"), (9.999999999999999e-51, "1.0e-50"), (1e-50, "1.0e-50"),
    (2.3e-5, "2.3e-5"), (1e-6, "1.0e-6"), (1.5e-7, "1.5e-7"), (1.25e-7, "1.2e-7"),
    (123.0, "1.2e+2"), (0.5, "5.0e-1"), (1e21, "1.0e+21"), (1.25e22, "1.2e+22"),
    (float("nan"), "--"), (float("inf"), "--")])
def test_the_evalue_text_has_two_significant_digits(value, text):
    """Correction V12 (ruling T9-c): an E-value is written with two
    significant digits in scientific notation, the exponent without leading
    zeros; "0" for zero; "--" when not measured or not finite. Dash's grid
    wrote the number as JavaScript does, so a float such as
    9.999999999999999e-51 showed sixteen digits."""
    from nanometa_live.viewmodels import validation_reads as vr
    assert vr.evalue_text(value) == text


def test_the_exports_are_the_views(_isolated, tmp_path):
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    results = _synthetic(tmp_path)
    client, hub = _build(results)
    snap = hub.snapshot()
    config = client.app.state.config_service.effective_config(snap.status)
    for path, sample, name, query in (
            ("/validation/export", None, "all_samples", ""),
            ("/samples/barcode01/validation/export", "barcode01",
             "barcode01", "view=batch&batch=1"),
            ("/samples/barcode04/validation/export", "barcode04",
             "barcode04", "")):
        r = client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "text/csv; charset=utf-8"
        assert r.headers["content-disposition"] == (
            f'attachment; filename="blast_validation_{name}.csv"')
        mode, batch = ("batch", "1") if query else ("cumulative", None)
        expected = vv.validation_csv(vv.gather_validation(
            config=config, backend_status=snap.status, sample=sample,
            main_dir=results, view_mode=mode, batch=batch))
        assert r.text == expected
    rows = list(csv.reader(io.StringIO(
        client.get("/api/v1/validation/export").text)))
    assert len(rows) == 1 + 4  # four BLAST results
    empty = list(csv.reader(io.StringIO(client.get(
        "/api/v1/samples/barcode04/validation/export").text)))
    assert empty[0] == ["state", "message"]
    assert empty[1][0] == "sample_without_results"

    r = client.get("/api/v1/samples/barcode01/validation/1773/reads/export")
    assert r.status_code == 200
    assert r.headers["content-type"] == (
        "text/tab-separated-values; charset=utf-8")
    assert r.headers["content-disposition"] == (
        'attachment; filename="barcode01_taxid1773_per_read.tsv"')
    view = vv.gather_validation(config=config, backend_status=snap.status,
                                sample="barcode01", main_dir=results)
    row = next(x for x in view.rows if x.key == "barcode01|1773|blast")
    assert r.text == vr.reads_tsv(row=row, main_dir=results)
    lines = r.text.splitlines()
    assert lines[0].split("\t") == list(vr.COLUMNS)
    assert len(lines) == 1 + 3200  # every read, not one page
    r = client.get("/api/v1/samples/barcode03/validation/562/reads/export")
    assert r.text.splitlines()[1].split("\t") == ["no_reads",
                                                  vr.NO_READS_MESSAGE]


def test_an_export_names_no_unsafe_character():
    from nanometa_live.api.validation import (
        reads_export_filename, validation_export_filename)
    assert validation_export_filename(None) == \
        "blast_validation_all_samples.csv"
    assert validation_export_filename('bar"code\r\n01') == \
        "blast_validation_barcode01.csv"
    assert validation_export_filename("..") == "blast_validation_sample.csv"
    assert reads_export_filename('a"/b', 4005020) == \
        "ab_taxid4005020_per_read.tsv"
    assert reads_export_filename("..", 1) == "sample_taxid1_per_read.tsv"


def test_an_unexpected_export_failure_is_the_error_views_csv(_isolated,
                                                             tmp_path):
    from nanometa_live.api.validation import error_view
    from nanometa_live.viewmodels import validation as vv
    results = _synthetic(tmp_path)
    client, _hub = _build(results)
    with patch(f"{ROUTE_MODULE}.gather_validation",
               side_effect=RuntimeError("boom")):
        r = client.get("/api/v1/validation/export")
    assert r.status_code == 200
    assert r.text == vv.validation_csv(error_view(None, "RuntimeError."))
    with patch(f"{READS_MODULE}.reads_tsv", side_effect=RuntimeError("bad")):
        r = client.get(
            "/api/v1/samples/barcode01/validation/1773/reads/export")
    assert r.status_code == 200
    assert r.text.splitlines()[1].startswith("error\t")


# --------------------------------------------------------------------------- #
# The models
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("module, dc_name, model_name", [
    (VIEW_MODULE, "ValidationView", "ValidationViewModel"),
    (VIEW_MODULE, "BatchState", "ValidationBatchView"),
    (VIEW_MODULE, "Diagnosis", "ValidationDiagnosisView"),
    (VIEW_MODULE, "MethodSummary", "ValidationSummaryView"),
    (READS_MODULE, "ReadsView", "ValidationReadsViewModel"),
    (READS_MODULE, "Histogram", "ValidationHistogramView"),
    (READS_MODULE, "ReadsPage", "ValidationReadsPageView")])
def test_models_carry_exactly_the_dataclass_fields(module, dc_name,
                                                   model_name):
    from nanometa_live.api import models
    vm = importlib.import_module(module)
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    assert dc_fields == set(getattr(models, model_name).model_fields)


def test_a_row_carries_the_fields_the_page_draws():
    from nanometa_live.api import models
    from nanometa_live.viewmodels.validation import ValidationRow
    dc_fields = {f.name for f in dataclasses.fields(ValidationRow)}
    assert set(models.ValidationRowView.model_fields) == API_ROW_FIELDS
    # The length's text is written by ``alignment_length_text`` (T4-f(c)).
    assert API_ROW_FIELDS - {"alignment_length_mean_text"} <= dc_fields


def test_the_literals_are_the_view_models_words():
    from nanometa_live.api import models
    from nanometa_live.app.tabs.validation_status_helpers import (
        _EMPTY_STATE_VIEW)
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    assert set(get_args(models.ValidationState)) == {
        vv.STATE_OK, vv.STATE_DIAGNOSTIC, vv.STATE_ERROR}
    assert set(get_args(models.ValidationStatus)) == set(vv.STATUS_WORDS)
    assert get_args(models.ValidationViewMode) == vv.VIEW_MODES
    assert set(get_args(models.ValidationDiagnosisCode)) == (
        set(_EMPTY_STATE_VIEW) | {vv.NO_CONFIG_DIAGNOSIS[0]})
    assert set(get_args(models.ValidationReadsState)) == {
        vr.STATE_OK, vr.STATE_NO_READS, vr.STATE_ERROR}


def test_the_query_parameters_are_documented_as_text():
    """``view``, ``batch`` and ``offset`` are documented optional string
    parameters, so a client may send any text; the taxid is a string path
    parameter, so a non-number is a 404 with a sentence, never a 422."""
    from unittest.mock import MagicMock
    from nanometa_live.api.app import create_api
    schema = create_api(MagicMock(), MagicMock(), MagicMock()).openapi()
    paths = {"/api/v1/validation": {"view", "batch"},
             "/api/v1/samples/{sample}/validation": {"view", "batch"},
             "/api/v1/validation/export": {"view", "batch"},
             "/api/v1/samples/{sample}/validation/export": {"view", "batch"},
             "/api/v1/samples/{sample}/validation/{taxid}/reads": {
                 "view", "batch", "offset"},
             "/api/v1/samples/{sample}/validation/{taxid}/reads/export": {
                 "view", "batch"}}
    for path, names in paths.items():
        params = schema["paths"][path]["get"].get("parameters", [])
        query = {p["name"]: p for p in params if p["in"] == "query"}
        assert set(query) == names, path
        for p in query.values():
            assert p["required"] is False
            assert {"type": "string"} in p["schema"]["anyOf"], p
        for p in params:
            if p["in"] == "path":
                assert p["schema"]["type"] == "string", (path, p)


# --------------------------------------------------------------------------- #
# At scale: 129 watched organisms by 24 samples
# --------------------------------------------------------------------------- #

#: The working budget of a reads page (bytes), and the ceiling of
#: ``GET /validation`` at 129 x 24 set by ruling T4-c: the measured
#: 2,070,304 bytes with about 10% headroom (the plan's 1 MB budget is not
#: met at this scale).
READS_PAGE_BUDGET = 32_000
VALIDATION_CEILING = 2_280_000


@pytest.fixture(scope="module")
def scale(tmp_path_factory):
    return scale_tree(tmp_path_factory.mktemp("val129"))


def _scale_client(scale, monkeypatch, wm):
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(scale_entries()))
    client, hub = _build(scale)
    assert len(hub.snapshot().samples) == SCALE_SAMPLES
    return client


def _size(client, path):
    r = client.get(f"/api/v1{path}")
    assert r.status_code == 200, path
    return len(r.content), r.json()


def test_payload_budgets(_isolated, monkeypatch, scale):
    """A reads page within 32,000 bytes; the page's sizes at 129 x 24
    printed (the ceiling of ``GET /validation`` is pinned by
    ``test_the_validation_payload_ceiling_at_129_x_24``)."""
    client = _scale_client(scale, monkeypatch, _isolated)
    size, body = _size(client, "/validation")
    rows = len(body["view"]["rows"])
    assert body["view"]["state"] == "ok"
    assert rows == SCALE_ORGANISMS * SCALE_SAMPLES
    one, one_body = _size(client, "/samples/barcode01/validation")
    page, reads = _size(client, f"/samples/barcode01/validation/"
                                f"{scale_reads_taxid()}/reads")
    assert reads["reads"]["state"] == "ok"
    assert len(reads["reads"]["page"]["rows"]) == 50
    print(f"\nGET /validation at 129 x 24: {size} bytes, {rows} rows, "
          f"{size / rows:.0f} bytes per row; one sample: {one} bytes, "
          f"{len(one_body['view']['rows'])} rows; a reads page: {page} bytes")
    assert page <= READS_PAGE_BUDGET, page


def test_the_validation_payload_ceiling_at_129_x_24(_isolated, monkeypatch,
                                                   scale):
    """Ruling T4-c: ``GET /validation`` at 129 watched organisms by 24
    samples was measured at 2,070,304 bytes on 2026-11-30, 3,096 BLAST
    results of about 669 bytes each (the response carries the BLAST rows
    with the fields the page draws, T4-a, and the length's text, T4-f(c)).
    That is above the 1 MB working budget, so the measured figure is pinned
    with about 10% headroom. The realistic sizes measured the same day on
    the same generator: 129 watched by 2 samples, 174,389 bytes (258
    results); 20 watched by 24 samples, 324,095 bytes (480 results); one
    sample of the 129 x 24 tree is within the 1 MB budget as well
    (``test_payload_budgets`` prints it)."""
    client = _scale_client(scale, monkeypatch, _isolated)
    size, body = _size(client, "/validation")
    print(f"\nGET /validation at 129 x 24: {size} bytes")
    assert len(body["view"]["rows"]) == SCALE_ORGANISMS * SCALE_SAMPLES
    assert size <= VALIDATION_CEILING, size


# --------------------------------------------------------------------------- #
# The fixtures
# --------------------------------------------------------------------------- #

def test_the_validation_fixtures_hold_what_the_brief_names():
    from nanometa_live.api import models
    root = Path(__file__).resolve().parent / "fixtures" / "api"

    def group(name):
        return {p.stem.split(".", 1)[1]: json.loads(p.read_text())
                for p in root.glob(f"{name}.*.json")}

    val, reads = group("validation"), group("validation_reads")
    assert {"populated", "one_sample", "batch", "disabled", "no_folder",
            "no_species", "missing_databases", "running_realtime", "waiting",
            "blast_not_run", "sample_without_results", "failed",
            "error"} <= set(val)
    assert {"ok", "sampled", "no_reads", "error"} <= set(reads)
    assert {b["view"]["state"] for b in val.values()} == set(
        get_args(models.ValidationState))
    codes = {name: b["view"]["diagnosis"]["code"] for name, b in val.items()
             if b["view"]["diagnosis"]}
    assert {codes[n] for n in ("disabled", "no_folder", "no_species",
                               "missing_databases", "running_realtime",
                               "waiting")} == {
        "disabled", "no_results_dir", "no_species", "missing_dbs",
        "running_realtime", "waiting"}
    assert val["blast_not_run"]["view"]["blast_state"] == "not_run"
    assert val["sample_without_results"]["view"]["blast_state"] == \
        "sample_without_results"
    assert "failed" in {r["status"] for r in val["failed"]["view"]["rows"]}
    assert val["batch"]["view"]["batch"]["mode"] == "batch"
    assert {b["reads"]["state"] for b in reads.values()} == set(
        get_args(models.ValidationReadsState))
    assert reads["sampled"]["reads"]["sampled_note"]
    assert reads["ok"]["reads"]["sampled_note"] is None
