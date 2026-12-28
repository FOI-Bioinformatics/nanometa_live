"""The Genome Coverage and Consensus routes of the Validation page (plan 3f
Task 4).

GET /validation/coverage and /samples/{sample}/validation/coverage (the
section), /samples/{sample}/validation/{taxid}/coverage (one result's plots
and statistics), their CSV export, /validation/consensus and
/samples/{sample}/validation/consensus, and the consensus FASTA. Each route
reads one ``hub.snapshot()``; a sample is looked up in the hub's list and a
taxid among that sample's coverage-class or consensus results of the view
the query selects before any file is opened. The query is normalised, never
refused; a failure is the view's error state naming the exception's type
only, never a 500; nothing runs in a hub tick.
"""
import csv
import dataclasses
import importlib
import io
import json
from pathlib import Path
from typing import get_args
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests import qc_trees
from tests.organism_trees import build_watchlist_manager
from tests.validation_trees import (
    SCALE_ORGANISMS, SCALE_SAMPLES, config_for, scale_entries, scale_tree,
    write_consensus_cases, write_coverage_states, write_gtdb, write_minimap2_only)

pytestmark = pytest.mark.unit

COMPLETED = {"running": False, "completed": True,
             "pipeline_status": "completed"}
ROUTES = "nanometa_live.api.validation_coverage"
COVERAGE = "nanometa_live.viewmodels.validation_coverage"
DETAIL = "nanometa_live.viewmodels.validation_coverage_detail"
CONSENSUS = "nanometa_live.viewmodels.validation_consensus"
VIEW = "nanometa_live.viewmodels.validation"
NCBI = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}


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
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile.loaded_database_flags",
        lambda: dict(NCBI))
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
    _clear()
    yield wm
    _clear()


def _tree(tmp_path, writer=write_coverage_states, name="cov"):
    """The tree of ``writer``, with Kraken2 reports for barcode01 to 05 when
    the writer wrote none (the hub lists the samples it finds reports of)."""
    results = tmp_path / name / "results"
    writer(results)
    if not (results / "kraken2").is_dir():
        for i in range(1, 6):
            qc_trees.write_kreport(str(results), f"barcode{i:02d}", 900, 100)
    qc_trees.backdate(str(results))
    return str(results)


def _get(client, path, query=""):
    r = client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))
    assert r.status_code == 200, (path, query, r.status_code, r.text)
    return r.json()


def _config(client, hub):
    snap = hub.snapshot()
    return snap, client.app.state.config_service.effective_config(snap.status)


def _expected_section(client, hub, sample, view_mode="cumulative", batch=None):
    from nanometa_live.api.models import ValidationCoverageSectionView
    from nanometa_live.viewmodels.validation import gather_validation
    from nanometa_live.viewmodels.validation_coverage import coverage_section
    snap, config = _config(client, hub)
    view = gather_validation(config=config, backend_status=snap.status, sample=sample,
                             main_dir=snap.results_dir, view_mode=view_mode, batch=batch)
    return ValidationCoverageSectionView.from_view(
        coverage_section(view, config)).model_dump(mode="json"), view


def _row(client, hub, sample, taxid, view_mode="cumulative", batch=None):
    from nanometa_live.viewmodels.validation import gather_validation
    from nanometa_live.viewmodels.validation_texts import coverage_rows
    snap, config = _config(client, hub)
    view = gather_validation(config=config, backend_status=snap.status, sample=sample,
                             main_dir=snap.results_dir, view_mode=view_mode, batch=batch)
    return next(r for r in coverage_rows(view.rows) if r.taxid == taxid)


def _expected_detail(client, hub, sample, taxid, min_mapq=0, depth=10, batch=None):
    from nanometa_live.api.models import ValidationCoverageDetailView
    from nanometa_live.viewmodels.validation_coverage_detail import (
        gather_coverage_detail)
    row = _row(client, hub, sample, taxid, "batch" if batch else "cumulative", batch)
    detail = gather_coverage_detail(row=row, main_dir=hub.snapshot().results_dir,
                                    min_mapq=min_mapq, depth=depth, batch=batch)
    return ValidationCoverageDetailView.from_view(detail).model_dump(mode="json")


def _expected_consensus(client, hub, sample):
    from nanometa_live.api.models import ValidationConsensusViewModel
    from nanometa_live.viewmodels.validation_consensus import gather_consensus
    snap, config = _config(client, hub)
    view = gather_consensus(config=config, backend_status=snap.status, sample=sample,
                            main_dir=snap.results_dir)
    return ValidationConsensusViewModel.from_view(view).model_dump(mode="json")


# --------------------------------------------------------------------------- #
# The coverage section
# --------------------------------------------------------------------------- #

def test_the_section_routes_are_the_views(_isolated, tmp_path):
    results = _tree(tmp_path)
    client, hub = _build(results)
    for path, sample in (("/validation/coverage", None),
                         ("/samples/barcode01/validation/coverage", "barcode01")):
        body = _get(client, path)
        snap = hub.snapshot()
        assert (body["epoch"], body["results_dir"]) == (snap.epoch, results)
        expected, view = _expected_section(client, hub, sample)
        assert body["section"] == expected
        assert body["section"]["state"] == "ok"
        assert body["section"]["coverage_state"] == "results"
        assert body["sample"] == view.sample
        assert body["batch"]["mode"] == "cumulative"
    cards = _get(client, "/validation/coverage")["section"]["cards"]
    assert {(c["sample_id"], c["taxid"]) for c in cards} >= {
        ("barcode01", 1773), ("barcode05", 263), ("barcode04", 1639)}
    assert all(c["metric_label"] == "Mapping Confidence" for c in cards)


def test_the_section_carries_the_banner_lines_of_its_view(_isolated, tmp_path):
    """The response states the scope and criteria lines of the Validation
    view the section is built from, so the Genome Coverage sub-tab draws the
    page's banner without the /validation request (Task 6 review, I1); also
    in a view that is not ok."""
    results = _tree(tmp_path)
    client, hub = _build(results)
    for path, sample in (("/validation/coverage", None),
                         ("/samples/barcode01/validation/coverage", "barcode01")):
        body = _get(client, path)
        _expected, view = _expected_section(client, hub, sample)
        assert (body["scope_text"], body["criteria_text"]) == (view.scope_text, view.criteria_text)
        assert body["scope_text"] and body["criteria_text"]
    client, hub = _build(results, blast_validation=False)
    body = _get(client, "/validation/coverage")
    _expected, view = _expected_section(client, hub, None)
    assert body["section"]["state"] == "diagnostic"
    assert (body["scope_text"], body["criteria_text"]) == (view.scope_text, view.criteria_text)


def test_the_section_states_are_data(_isolated, tmp_path):
    """not_run (method blast), the diagnosis of a disabled run and of a
    missing folder, and the error state: each a state of the section."""
    blast_only = _tree(tmp_path, write_gtdb, "blast_only")
    client, _hub = _build(blast_only, method="blast")
    s = _get(client, "/validation/coverage")["section"]
    assert (s["state"], s["coverage_state"], s["coverage_title"]) == (
        "ok", "not_run", "Coverage Not Run")
    results = _tree(tmp_path)
    client, _hub = _build(results, blast_validation=False)
    s = _get(client, "/validation/coverage")["section"]
    assert (s["state"], s["diagnosis"]["code"]) == ("diagnostic", "disabled")
    client, _hub = _build(str(tmp_path / "never" / "results"))
    s = _get(client, "/validation/coverage")["section"]
    assert (s["state"], s["diagnosis"]["code"]) == ("diagnostic", "no_results_dir")
    client, _hub = _build(results)
    with patch(f"{COVERAGE}.coverage_cards", side_effect=RuntimeError("secret")):
        s = _get(client, "/validation/coverage")["section"]
    assert s["state"] == "error" and "RuntimeError" in s["message"]
    assert "secret" not in json.dumps(s)


def test_the_batch_view_is_applied_and_stated(_isolated, tmp_path):
    results = _tree(tmp_path)
    client, hub = _build(results)
    body = _get(client, "/validation/coverage", "view=batch&batch=1")
    assert (body["batch"]["mode"], body["batch"]["batch"]) == ("batch", "1")
    assert body["section"] == _expected_section(client, hub, None, "batch", "1")[0]
    assert [(c["sample_id"], c["taxid"]) for c in body["section"]["cards"]] == [
        ("barcode01", 1773)]


# --------------------------------------------------------------------------- #
# The coverage detail
# --------------------------------------------------------------------------- #

DETAIL_CASES = [
    # (name, sample, taxid, query, state)
    ("whole_genome", "barcode01", 1773, "", "ok"),
    ("amplicon", "barcode05", 263, "", "ok"),
    ("filtered", "barcode05", 562, "min_mapq=10", "filtered"),
    ("no_paf", "barcode04", 1773, "", "no_paf"),
    ("error", "barcode04", 1639, "", "error"),
    ("batch", "barcode01", 1773, "view=batch&batch=1", "ok"),
]


@pytest.mark.parametrize("name, sample, taxid, query, state", DETAIL_CASES,
                         ids=[c[0] for c in DETAIL_CASES])
def test_the_detail_route_is_the_view(_isolated, tmp_path, name, sample, taxid,
                                      query, state):
    results = _tree(tmp_path)
    client, hub = _build(results)
    body = _get(client, f"/samples/{sample}/validation/{taxid}/coverage", query)
    assert (body["epoch"], body["results_dir"]) == (hub.snapshot().epoch, results)
    detail = body["detail"]
    assert detail["state"] == state, detail["message"]
    batch = "1" if "batch=1" in query else None
    mapq = 10 if "min_mapq" in query else 0
    assert detail == _expected_detail(client, hub, sample, taxid, mapq, 10, batch)
    if state == "ok":
        assert all(isinstance(x, int) for x in detail["depth"]["x"])
        assert detail["depth"]["threshold_label"] == "10x threshold"
    if name == "amplicon":
        assert detail["depth"]["x_range"] == {"start": 221, "end": 1076}
        assert detail["caveat"]
    if name == "batch":
        assert detail["horizon_note"] == "Coverage of batch 1 only, not the run so far."
    if name == "error":
        assert detail["message"] == (
            "The coverage file could not be read: UnicodeDecodeError.")


def test_the_threshold_and_filter_are_applied_and_stated(_isolated, tmp_path):
    results = _tree(tmp_path)
    client, _hub = _build(results)
    d = _get(client, "/samples/barcode01/validation/1773/coverage",
             "min_mapq=20&depth=3")["detail"]
    assert (d["applied_min_mapq"], d["applied_depth"]) == (20, 3)
    assert d["depth"]["threshold_label"] == "3x threshold"


# --------------------------------------------------------------------------- #
# Consensus and its FASTA
# --------------------------------------------------------------------------- #

def test_the_consensus_routes_are_the_views(_isolated, tmp_path):
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, hub = _build(results)
    for path, sample in (("/validation/consensus", None),
                         ("/samples/barcode02/validation/consensus", "barcode02")):
        body = _get(client, path)
        assert (body["epoch"], body["results_dir"]) == (hub.snapshot().epoch, results)
        assert body["consensus"] == _expected_consensus(client, hub, sample)
        assert body["consensus"]["state"] == "ok"
        assert "fasta_name" not in body["consensus"]["rows"][0]
    rows = {(r["sample_id"], r["taxid"]): r
            for r in _get(client, "/validation/consensus")["consensus"]["rows"]}
    masked = [b for b in rows[("barcode02", 1639)]["badges"] if b["label"] == "Masked (N)"]
    assert masked == [{"label": "Masked (N)", "text": "20.0%", "level": "caution"}]


def test_the_consensus_in_the_batch_view_says_it_is_the_run_so_far(_isolated, tmp_path):
    """F-4 of the final review: ``view=batch`` adds the sentence that the
    consensus covers the run so far; the rows are the cumulative view's."""
    from nanometa_live.viewmodels.validation_consensus import RUN_SO_FAR_NOTE
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, _hub = _build(results)
    for path in ("/validation/consensus", "/samples/barcode01/validation/consensus"):
        plain = _get(client, path)["consensus"]
        batch = _get(client, path, "view=batch&batch=1")["consensus"]
        assert plain["horizon_note"] is None
        assert batch["horizon_note"] == RUN_SO_FAR_NOTE
        assert batch["rows"] == plain["rows"]
        assert _get(client, path, "view=nonsense")["consensus"]["horizon_note"] is None


def test_the_consensus_states_are_data(_isolated, tmp_path):
    results = _tree(tmp_path, write_minimap2_only, "mm2")
    client, _hub = _build(results, method="minimap2")
    c = _get(client, "/validation/consensus")["consensus"]
    assert (c["state"], c["consensus_state"]) == ("ok", "not_generated")
    client, _hub = _build(results, blast_validation=False)
    c = _get(client, "/validation/consensus")["consensus"]
    assert (c["state"], c["diagnosis"]["code"]) == ("diagnostic", "disabled")
    client, _hub = _build(results)
    _clear()  # the not_generated view above is memoised under this epoch
    with patch(f"{CONSENSUS}.collect_consensus_results",
               side_effect=RuntimeError("secret")):
        c = _get(client, "/validation/consensus")["consensus"]
    assert c["state"] == "error" and "RuntimeError" in c["message"]
    assert "secret" not in json.dumps(c)


def test_the_fasta_is_served_as_an_attachment(_isolated, tmp_path):
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, _hub = _build(results)
    r = client.get("/api/v1/samples/barcode05/validation/263/consensus.fasta")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["content-disposition"] == (
        'attachment; filename="barcode05_taxid263_consensus.fasta"')
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content == (Path(results) / "validation" / "consensus"
                         / "barcode05_taxid263.consensus.fasta").read_bytes()
    # No consensus, a FASTA missing on disk: 404 with a sentence.
    for sample, taxid in (("barcode03", 562), ("barcode02", 263)):
        r = client.get(f"/api/v1/samples/{sample}/validation/{taxid}/consensus.fasta")
        assert r.status_code == 404, (sample, taxid)
        assert "consensus FASTA" in r.json()["detail"]


def test_the_fasta_headers_are_built_before_the_file_is_opened(_isolated, tmp_path):
    """A failure building the attachment headers opens no FASTA, so no
    handle is left open (C6)."""
    results = _tree(tmp_path, write_consensus_cases, "cons")
    from fastapi.testclient import TestClient
    client, _hub = _build(results)
    client = TestClient(client.app, raise_server_exceptions=False)
    opened = []

    def fasta_for(main_dir, row):
        from nanometa_live.viewmodels.validation_consensus import fasta_for as real
        handle = real(main_dir, row)
        opened.append(handle)
        return handle

    with patch(f"{ROUTES}.fasta_for", side_effect=fasta_for), \
            patch(f"{ROUTES}._attachment", side_effect=RuntimeError("headers")):
        r = client.get("/api/v1/samples/barcode05/validation/263/consensus.fasta")
    assert r.status_code == 500
    assert opened == [], "the FASTA was opened before the headers were built"


def test_a_fasta_outside_the_consensus_folder_is_refused(_isolated, tmp_path):
    """Review Focus 4 (V21): a FASTA that is a symbolic link to a file
    outside, and a consensus folder that is a link to a folder outside,
    are refused with a sentence; nothing outside is served."""
    results = Path(_tree(tmp_path, write_consensus_cases, "cons"))
    secret = tmp_path / "secret.fasta"
    secret.write_text(">secret\nACGTACGT\n")
    fasta = results / "validation" / "consensus" / "barcode05_taxid263.consensus.fasta"
    fasta.unlink()
    fasta.symlink_to(secret)
    client, _hub = _build(str(results))
    r = client.get("/api/v1/samples/barcode05/validation/263/consensus.fasta")
    assert r.status_code == 404
    assert "secret" not in r.text and "ACGT" not in r.text
    assert r.json()["detail"] == vcons_refused("barcode05", 263)
    # The whole consensus folder a link to a folder outside the results.
    other = Path(_tree(tmp_path, write_consensus_cases, "other"))
    cdir = other / "validation" / "consensus"
    outside = tmp_path / "outside_consensus"
    cdir.rename(outside)
    cdir.symlink_to(outside, target_is_directory=True)
    client, _hub = _build(str(other))
    assert _get(client, "/samples/barcode05/validation/consensus")["consensus"]["rows"]
    r = client.get("/api/v1/samples/barcode05/validation/263/consensus.fasta")
    assert r.status_code == 404
    assert r.json()["detail"] == vcons_refused("barcode05", 263)


def vcons_refused(sample, taxid):
    from nanometa_live.viewmodels.validation_consensus import fasta_refused
    return fasta_refused(sample, taxid)


# --------------------------------------------------------------------------- #
# Gates, queries, snapshots, the tick
# --------------------------------------------------------------------------- #

_FILE_CALLS = [
    f"{DETAIL}.parse_paf_coverage",
    f"{DETAIL}.paf_path_for",
    f"{CONSENSUS}.fasta_for",
    "nanometa_live.core.utils.reports_loader.open_file_beneath",
]
_LOADERS = _FILE_CALLS + [
    "nanometa_live.api.validation.gather_validation",
    f"{ROUTES}.gather_consensus",
    f"{CONSENSUS}.gather_consensus",
    f"{CONSENSUS}.collect_consensus_results",
    f"{VIEW}.get_validation_parser",
]
SUFFIXES = ["validation/coverage", "validation/coverage/export",
            "validation/1773/coverage", "validation/consensus",
            "validation/1773/consensus.fasta"]


def test_unknown_sample_is_404_and_opens_no_file(_isolated, tmp_path):
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, _hub = _build(results)
    _get(client, "/validation/coverage")  # the hub has ticked
    names = ["nope", "%2e%2e", "%2e%2e%2f", "a%2Fb", "All%20Samples", "BARCODE01",
             "barcode01%2F..%2Fbarcode02"]
    patches = [patch(n) for n in _LOADERS]
    mocks = [p.start() for p in patches]
    try:
        for name in names:
            for suffix in SUFFIXES:
                r = client.get(f"/api/v1/samples/{name}/{suffix}?view=batch")
                assert r.status_code == 404, (name, suffix)
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/nope/validation/consensus")
    assert r.json()["detail"] == 'No sample named "nope" in the current results.'


def test_a_taxid_not_among_the_samples_results_is_404(_isolated, tmp_path):
    """A coverage detail of a BLAST-only result (barcode01/1280), of another
    sample's taxid (263 is barcode05's), of a taxid nobody has, a non-number;
    a FASTA of a taxid without a consensus result in that sample: 404 with a
    sentence, and no PAF or FASTA looked up or opened."""
    results = _tree(tmp_path)
    client, _hub = _build(results)
    _get(client, "/samples/barcode01/validation/coverage")
    cases = [("barcode01", "1280"), ("barcode01", "263"), ("barcode01", "999"),
             ("barcode01", "abc"), ("barcode01", "1773.0"), ("barcode01", "-1773"),
             ("barcode01", "9" * 40)]
    patches = [patch(n) for n in _FILE_CALLS]
    mocks = [p.start() for p in patches]
    try:
        for sample, taxid in cases:
            r = client.get(f"/api/v1/samples/{sample}/validation/{taxid}/coverage")
            assert r.status_code == 404, (sample, taxid, r.text)
            r = client.get(f"/api/v1/samples/{sample}/validation/{taxid}/consensus.fasta")
            assert r.status_code == 404, (sample, taxid, r.text)
        # In the batch view barcode05/263 has no coverage result.
        r = client.get("/api/v1/samples/barcode05/validation/263/coverage"
                       "?view=batch&batch=1")
        assert r.status_code == 404
        assert sum(m.call_count for m in mocks) == 0
    finally:
        for p in patches:
            p.stop()
    r = client.get("/api/v1/samples/barcode01/validation/1280/coverage")
    assert r.json()["detail"] == (
        'No coverage result for taxid "1280" in sample "barcode01" in the '
        "current results.")
    r = client.get("/api/v1/samples/barcode01/validation/abc/consensus.fasta")
    assert r.json()["detail"] == (
        'No consensus result for taxid "abc" in sample "barcode01" in the '
        "current results.")


MALFORMED = [
    ("min_mapq=-1&depth=0", (0, 1)),
    ("min_mapq=61&depth=5000", (60, 1000)),
    ("min_mapq=abc&depth=abc", (0, 10)),
    ("min_mapq=1&min_mapq=2&depth=5&depth=6", (0, 10)),
    ("min_mapq=%ff%fe&depth=%00", (0, 10)),
    ("min_mapq=1e3&depth=10.5", (0, 10)),
    ("view=sideways&min_mapq=30&depth=20", (30, 20)),
    ("view=batch&batch=99&depth=7", (0, 7)),
]


@pytest.mark.parametrize("query, applied", MALFORMED, ids=[q for q, _ in MALFORMED])
def test_a_malformed_query_is_never_an_error(_isolated, tmp_path, query, applied):
    results = _tree(tmp_path)
    client, _hub = _build(results)
    d = _get(client, "/samples/barcode01/validation/1773/coverage", query)["detail"]
    assert d["state"] == "ok", d["message"]
    assert (d["applied_min_mapq"], d["applied_depth"]) == applied
    for path in ("/validation/coverage", "/samples/barcode01/validation/coverage",
                 "/validation/coverage/export", "/validation/consensus",
                 "/samples/barcode01/validation/consensus"):
        r = client.get(f"/api/v1{path}?{query}")
        assert r.status_code == 200, (path, query, r.text)


def test_one_snapshot_per_response(_isolated, tmp_path):
    """Snapshot on folder A, the session switched to folder B, no tick:
    every route answers with A's folder, epoch and results."""
    a = _tree(tmp_path, write_consensus_cases, "a")
    b = _tree(tmp_path, write_minimap2_only, "b")
    client, _hub = _build(a)
    paths = ["/validation/coverage", "/samples/barcode01/validation/coverage",
             "/samples/barcode01/validation/1773/coverage", "/validation/consensus",
             "/samples/barcode05/validation/consensus"]
    before = {p: _get(client, p) for p in paths}
    texts = {p: client.get(f"/api/v1{p}").content for p in (
        "/validation/coverage/export",
        "/samples/barcode05/validation/263/consensus.fasta")}
    assert before["/validation/coverage"]["results_dir"] == a
    client.app.state.config_service.adopt_launch(config_for(b))
    assert {p: _get(client, p) for p in paths} == before
    assert {p: client.get(f"/api/v1{p}").content for p in texts} == texts


def test_routes_add_nothing_to_the_tick(_isolated, tmp_path):
    """A real tick over a tree with coverage and consensus results calls none
    of the routes' builders (recording mocks: the hub catches Exception)."""
    results = _tree(tmp_path, write_consensus_cases, "cons")
    _client, hub = _build(results)
    names = [f"{ROUTES}.gather_coverage_detail", f"{ROUTES}.coverage_section",
             f"{ROUTES}.gather_consensus", f"{ROUTES}.fasta_for",
             f"{DETAIL}.parse_paf_coverage", f"{CONSENSUS}.collect_consensus_results",
             f"{COVERAGE}.coverage_cards", f"{VIEW}.gather_validation"]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        hub.tick()
        assert hub.snapshot().samples
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


# --------------------------------------------------------------------------- #
# Error messages, exports, models
# --------------------------------------------------------------------------- #

#: Every validation route, with what it answers.
ALL_ROUTES = [
    "/validation", "/samples/barcode01/validation", "/validation/export",
    "/samples/barcode01/validation/export",
    "/samples/barcode01/validation/1773/reads",
    "/samples/barcode01/validation/1773/reads/export",
    "/validation/coverage", "/samples/barcode01/validation/coverage",
    "/validation/coverage/export", "/samples/barcode01/validation/coverage/export",
    "/samples/barcode01/validation/1773/coverage",
    "/validation/consensus", "/samples/barcode01/validation/consensus",
]
SECRET = "secret text /home/operator/private"


def _assert_type_only(client, paths, typed=True):
    for path in paths:
        r = client.get(f"/api/v1{path}")
        assert r.status_code == 200, (path, r.status_code)
        assert SECRET not in r.text and "/home/operator" not in r.text, (path, r.text)
        if typed:
            assert "RuntimeError" in r.text, (path, r.text)


CONSENSUS_ROUTES = ["/validation/consensus", "/samples/barcode01/validation/consensus"]
EXPORTS = ["/validation/export", "/samples/barcode01/validation/export",
           "/samples/barcode01/validation/1773/reads/export",
           "/validation/coverage/export", "/samples/barcode01/validation/coverage/export"]


def test_error_messages_carry_the_type_only(_isolated, tmp_path, caplog):
    """Every validation route's error text names the exception's type, never
    its text, plan 3e's route-level fallbacks included; the text goes to the
    log, once per message."""
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, _hub = _build(results)
    boom = RuntimeError(SECRET)
    with caplog.at_level("WARNING", logger="nanometa_live"):
        # The Validation view fails in the route: every route reading it.
        with patch("nanometa_live.api.validation.gather_validation", side_effect=boom):
            _assert_type_only(client, [p for p in ALL_ROUTES if p not in CONSENSUS_ROUTES])
        # Each route's own fallback.
        with patch("nanometa_live.api.validation.target_reads", side_effect=boom), \
                patch("nanometa_live.api.validation.target_tsv", side_effect=boom), \
                patch(f"{ROUTES}.gather_coverage_detail", side_effect=boom), \
                patch(f"{ROUTES}.coverage_section", side_effect=boom), \
                patch(f"{ROUTES}.gather_consensus", side_effect=boom):
            _assert_type_only(client, [
                "/samples/barcode01/validation/1773/reads",
                "/samples/barcode01/validation/1773/reads/export",
                "/validation/coverage", "/samples/barcode01/validation/coverage",
                "/validation/coverage/export",
                "/samples/barcode01/validation/1773/coverage"] + CONSENSUS_ROUTES)
        with patch(f"{ROUTES}.coverage_csv", side_effect=boom), \
                patch("nanometa_live.api.validation.validation_csv",
                      side_effect=[boom, "state,message\n", boom, "state,message\n"]):
            _assert_type_only(client, EXPORTS[:2] + EXPORTS[3:], typed=False)
        with patch(f"{ROUTES}.fasta_for", side_effect=boom):
            r = client.get("/api/v1/samples/barcode05/validation/263/consensus.fasta")
        assert r.status_code == 404 and SECRET not in r.text
        # A per-read file the server cannot open: the OSError's type, never
        # its strerror (which a platform may fill with any text).
        from nanometa_live.viewmodels import validation_reads as vr
        vr.clear_reads_memo()
        refused = PermissionError(13, SECRET)
        with patch.object(vr, "open", side_effect=refused, create=True):
            for path in ("/samples/barcode01/validation/1773/reads",
                         "/samples/barcode01/validation/1773/reads/export"):
                r = client.get(f"/api/v1{path}")
                assert r.status_code == 200, (path, r.status_code)
                assert SECRET not in r.text, (path, r.text)
                assert "PermissionError" in r.text, (path, r.text)
    logged = [rec.getMessage() for rec in caplog.records if SECRET in rec.getMessage()]
    assert logged


def test_the_exports_are_the_views(_isolated, tmp_path):
    from nanometa_live.viewmodels.validation import gather_validation
    from nanometa_live.viewmodels.validation_coverage import (
        coverage_csv, coverage_section)
    results = _tree(tmp_path)
    client, hub = _build(results)
    snap, config = _config(client, hub)
    for path, sample, name, query in (
            ("/validation/coverage/export", None, "all_samples", ""),
            ("/samples/barcode01/validation/coverage/export", "barcode01",
             "barcode01", "view=batch&batch=1"),
            ("/samples/barcode03/validation/coverage/export", "barcode03",
             "barcode03", "")):
        r = client.get(f"/api/v1{path}" + (f"?{query}" if query else ""))
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "text/csv; charset=utf-8"
        assert r.headers["content-disposition"] == (
            f'attachment; filename="coverage_validation_{name}.csv"')
        mode, batch = ("batch", "1") if query else ("cumulative", None)
        view = gather_validation(config=config, backend_status=snap.status,
                                 sample=sample, main_dir=results, view_mode=mode,
                                 batch=batch)
        assert r.text == coverage_csv(coverage_section(view, config), view)
    rows = list(csv.reader(io.StringIO(
        client.get("/api/v1/validation/coverage/export").text)))
    assert rows[0][0] != "state" and len(rows) > 2


def test_an_export_names_no_unsafe_character():
    from nanometa_live.api.validation_coverage import (
        consensus_fasta_filename, coverage_export_filename)
    assert coverage_export_filename(None) == "coverage_validation_all_samples.csv"
    assert coverage_export_filename('bar"code\r\n01') == \
        "coverage_validation_barcode01.csv"
    assert coverage_export_filename("..") == "coverage_validation_sample.csv"
    assert consensus_fasta_filename('a"/b', 7) == "ab_taxid7_consensus.fasta"
    assert consensus_fasta_filename("..", 7) == "sample_taxid7_consensus.fasta"


@pytest.mark.parametrize("module, dc_name, model_name, left_out", [
    (COVERAGE, "CoverageSection", "ValidationCoverageSectionView", set()),
    (COVERAGE, "CoverageCard", "ValidationCoverageCardView", set()),
    (DETAIL, "CoverageDetail", "ValidationCoverageDetailView", set()),
    (DETAIL, "CoverageSeries", "ValidationCoverageSeriesView", set()),
    (DETAIL, "CoverageStat", "ValidationCoverageStatView", set()),
    (CONSENSUS, "ConsensusView", "ValidationConsensusViewModel", set()),
    (CONSENSUS, "ConsensusRow", "ValidationConsensusRowView", {"fasta_name"})])
def test_models_carry_exactly_the_dataclass_fields(module, dc_name, model_name,
                                                   left_out):
    from nanometa_live.api import models
    vm = importlib.import_module(module)
    dc_fields = {f.name for f in dataclasses.fields(getattr(vm, dc_name))}
    assert dc_fields - left_out == set(getattr(models, model_name).model_fields)


def test_the_literals_are_the_view_models_words():
    from nanometa_live.api import models
    from nanometa_live.viewmodels import validation_consensus as vcons
    from nanometa_live.viewmodels import validation_coverage_detail as vcd
    assert set(get_args(models.ValidationCoverageDetailState)) == {
        vcd.STATE_OK, vcd.STATE_FILTERED, vcd.STATE_NO_PAF, vcd.STATE_ERROR}
    assert set(get_args(models.ValidationCoverageLevel)) == {
        "good", "partial", "low", "none"}
    assert set(get_args(models.ValidationConsensusState)) == set(vcons.CONSENSUS_STATES)
    assert set(get_args(models.ValidationConsensusLevel)) == {
        vcons.LEVEL_NEUTRAL, vcons.LEVEL_CAUTION}


def test_the_query_parameters_are_documented_as_text():
    from unittest.mock import MagicMock
    from nanometa_live.api.app import create_api
    schema = create_api(MagicMock(), MagicMock(), MagicMock()).openapi()
    paths = {
        "/api/v1/validation/coverage": {"view", "batch"},
        "/api/v1/samples/{sample}/validation/coverage": {"view", "batch"},
        "/api/v1/validation/coverage/export": {"view", "batch"},
        "/api/v1/samples/{sample}/validation/coverage/export": {"view", "batch"},
        "/api/v1/samples/{sample}/validation/{taxid}/coverage": {
            "view", "batch", "min_mapq", "depth"},
        "/api/v1/validation/consensus": {"view", "batch"},
        "/api/v1/samples/{sample}/validation/consensus": {"view", "batch"},
        "/api/v1/samples/{sample}/validation/{taxid}/consensus.fasta": set(),
    }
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


def test_a_view_that_cannot_be_serialised_is_the_error_state(_isolated, tmp_path):
    from nanometa_live.api.validation import SERIALISE_FAILED
    results = _tree(tmp_path, write_consensus_cases, "cons")
    client, _hub = _build(results)
    real = importlib.import_module(ROUTES)
    good = real.coverage_section(*_section_args(client, _hub))
    with patch(f"{ROUTES}.coverage_section",
               return_value=dataclasses.replace(good, state="weird")):
        s = _get(client, "/validation/coverage")["section"]
    from nanometa_live.viewmodels.validation import ERROR_PREFIX
    assert (s["state"], s["message"]) == ("error", ERROR_PREFIX + SERIALISE_FAILED)
    detail = _get(client, "/samples/barcode01/validation/1773/coverage")["detail"]
    with patch(f"{ROUTES}.gather_coverage_detail", return_value=type(
            "D", (), {"__getattr__": lambda self, n: "weird"})()):
        d = _get(client, "/samples/barcode01/validation/1773/coverage")["detail"]
    assert d["state"] == "error" and detail["state"] == "ok"
    with patch(f"{ROUTES}.gather_consensus", return_value=type(
            "C", (), {"__getattr__": lambda self, n: "weird"})()):
        c = _get(client, "/validation/consensus")["consensus"]
    assert c["state"] == "error"


def _section_args(client, hub):
    from nanometa_live.viewmodels.validation import gather_validation
    snap, config = _config(client, hub)
    return gather_validation(config=config, backend_status=snap.status, sample=None,
                             main_dir=snap.results_dir), config


def test_a_section_memo_hit_builds_no_response_model(_isolated, tmp_path):
    """The second request for a memoised Validation view's section is
    served from the bytes kept with the view: no section and no response
    model is built, and the body is the same."""
    from nanometa_live.api.models import ValidationCoverageResponse
    results = _tree(tmp_path)
    client, _hub = _build(results)
    for path in ("/validation/coverage", "/samples/barcode01/validation/coverage"
                 "?view=batch&batch=1"):
        first = client.get(f"/api/v1{path}")
        with patch.object(ValidationCoverageResponse, "from_view",
                          wraps=ValidationCoverageResponse.from_view) as built, \
                patch(f"{ROUTES}.coverage_section") as section:
            second = client.get(f"/api/v1{path}")
        assert (built.call_count, section.call_count) == (0, 0), path
        assert second.content == first.content
        assert second.json()["section"]["state"] == "ok"


# --------------------------------------------------------------------------- #
# Payloads: a 5 Mbp reference, and the section at 129 x 24
# --------------------------------------------------------------------------- #

#: Plan 3f's working budget of one coverage detail response (bytes).
DETAIL_BUDGET = 96_000
#: The ceiling of ``GET /validation/coverage`` at 129 x 24: the measured size
#: with about 10% headroom (see the test's docstring).
COVERAGE_CEILING = 2_140_000


def test_the_detail_payload_at_5_mbp(_isolated, tmp_path):
    """A 5 Mbp reference at about 50x and a reference of 200 contigs: the
    detail is within 96,000 bytes and sends at most about 5,000 depth
    points."""
    from scripts.perf.fixtures import (
        LARGE_REFERENCE, MULTICONTIG_REFERENCE, write_coverage_reference)
    results = Path(_tree(tmp_path, write_minimap2_only, "large"))
    write_coverage_reference(results, "barcode01", 9001, **LARGE_REFERENCE)
    write_coverage_reference(results, "barcode02", 9002, **MULTICONTIG_REFERENCE)
    qc_trees.backdate(str(results))
    client, _hub = _build(str(results), method="minimap2")
    for sample, taxid in (("barcode01", 9001), ("barcode02", 9002)):
        r = client.get(f"/api/v1/samples/{sample}/validation/{taxid}/coverage")
        assert r.status_code == 200
        detail = r.json()["detail"]
        assert detail["state"] == "ok", detail["message"]
        print(f"\ncoverage detail {sample}/{taxid}: {len(r.content):,} bytes, "
              f"{len(detail['depth']['x'])} depth points")
        assert len(detail["depth"]["x"]) <= 5_010
        assert len(r.content) <= DETAIL_BUDGET, len(r.content)


def test_the_detail_at_9999_positions_sends_at_most_5000_points(_isolated, tmp_path):
    """S-M4 of the final review: Dash's step of ``n // 5000`` sent up to
    about 10,000 depth points for a reference of 5,001 to 9,999 positions
    (above the 96 kB budget); the step is ``ceil(n / 5000)``."""
    from scripts.perf.fixtures import write_coverage_reference
    results = Path(_tree(tmp_path, write_minimap2_only, "n9999"))
    write_coverage_reference(results, "barcode01", 9003, n_contigs=1, contig_len=9_999)
    qc_trees.backdate(str(results))
    client, _hub = _build(str(results), method="minimap2")
    r = client.get("/api/v1/samples/barcode01/validation/9003/coverage")
    detail = r.json()["detail"]
    assert detail["state"] == "ok", detail["message"]
    print(f"\ncoverage detail at 9,999 positions: {len(r.content):,} bytes, "
          f"{len(detail['depth']['x'])} depth points")
    assert len(detail["depth"]["x"]) <= 5_000
    assert len(r.content) <= DETAIL_BUDGET, len(r.content)


@pytest.fixture(scope="module")
def scale(tmp_path_factory):
    return scale_tree(tmp_path_factory.mktemp("cov129"))


def test_the_coverage_section_ceiling_at_129_x_24(_isolated, monkeypatch, scale):
    """``GET /validation/coverage`` at 129 watched organisms by 24 samples,
    as plan 3e ruling T4-c: measured at 1,944,602 bytes on 2026-11-30, 3,096
    coverage cards of about 628 bytes each (the cards, the selector's
    entries and the summary), pinned with about 10% headroom. One sample of
    that tree is about 81 kB."""
    monkeypatch.setattr(_isolated, "_watchlist_manager",
                        build_watchlist_manager(scale_entries()))
    client, hub = _build(scale)
    assert len(hub.snapshot().samples) == SCALE_SAMPLES
    r = client.get("/api/v1/validation/coverage")
    assert r.status_code == 200
    section = r.json()["section"]
    print(f"\nGET /validation/coverage at 129 x 24: {len(r.content):,} bytes, "
          f"{len(section['cards'])} cards")
    assert len(section["cards"]) == SCALE_ORGANISMS * SCALE_SAMPLES
    assert len(r.content) <= COVERAGE_CEILING, len(r.content)


# --------------------------------------------------------------------------- #
# The fixtures
# --------------------------------------------------------------------------- #

def test_the_coverage_and_consensus_fixtures_hold_what_the_brief_names():
    from nanometa_live.api import models
    root = Path(__file__).resolve().parent / "fixtures" / "api"

    def group(name):
        return {p.stem.split(".", 1)[1]: json.loads(p.read_text())
                for p in root.glob(f"{name}.*.json")}

    section, detail, consensus = (group("validation_coverage"),
                                  group("validation_coverage_detail"),
                                  group("validation_consensus"))
    assert {"populated", "one_sample", "batch", "not_run", "none_confirmed",
            "disabled", "error"} <= set(section)
    assert {"whole_genome", "amplicon", "filtered", "no_paf", "batch",
            "error"} <= set(detail)
    assert {"populated", "one_sample", "not_generated", "disabled",
            "error"} <= set(consensus)
    assert {b["detail"]["state"] for b in detail.values()} == set(
        get_args(models.ValidationCoverageDetailState))
    assert detail["amplicon"]["detail"]["depth"]["x_range"] is not None
    assert detail["batch"]["detail"]["horizon_note"]
    assert {b["section"]["state"] for b in section.values()} == {
        "ok", "diagnostic", "error"}
    assert {b["consensus"]["state"] for b in consensus.values()} == {
        "ok", "diagnostic", "error"}
    levels = {b["level"] for c in consensus.values() for r in c["consensus"]["rows"]
              for b in r["badges"]}
    assert levels == {"neutral", "caution"}
