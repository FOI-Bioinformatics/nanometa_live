"""The per-read BLAST view (plan 3e Task 3).

``gather_reads`` states what Dash's per-read detail shows for one BLAST
result: three histograms binned in Python over every read (ruling 2), the
confidence call (correction V3: it weighs the measured reference coverage,
never per-read query coverage), the top subjects and one page of 50 reads in
Dash's order (ruling 3). ``reads_tsv`` holds every read's best hit (V4).
The parse is memoised per file version (Review Focus 5).
"""
import json
import logging
import os
import random
import sys
from dataclasses import asdict, fields, replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from nanometa_live.core.parsers.blast_validation_parser import parse_blast_per_read
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.viewmodels import validation_reads as vr
from nanometa_live.viewmodels.validation import ValidationRow

pytestmark = pytest.mark.unit

HEADER = "qseqid\tsseqid\tpident\tlength\tbitscore\tevalue\tqcovs"
NOT_MEASURED_REASON = "Reference coverage was not measured for this result."
EMPTY_NOTE = "No per-read BLAST data on disk for this organism."


def _lines(n_reads: int, seed: int, dup_every: int = 5):
    """Fifteen-column BLAST lines: ``n_reads`` reads, every ``dup_every``-th
    with a second, weaker HSP; varied identity, length and bitscore; most
    reads on one subject."""
    rng = random.Random(seed)
    out = []
    for i in range(n_reads):
        pident = round(rng.uniform(85.0, 100.0), 2)
        length = rng.randint(300, 4000)
        bitscore = round(rng.uniform(100.0, 7000.0), 2)
        subject = "NC_000913.3" if rng.random() < 0.85 else f"NZ_CP{rng.randint(1, 9)}"
        evalue = f"{rng.uniform(1, 9):.1f}e-{rng.randint(20, 180)}"
        qcovs = rng.randint(40, 100)
        hits = [(pident, bitscore)]
        if i % dup_every == 0:
            hits.append((round(pident - 1.0, 2), round(bitscore / 2, 2)))
        for p, b in hits:
            out.append("\t".join(str(v) for v in (
                f"read_{i}", subject, p, length, 3, 0, 1, length, 1, length,
                evalue, b, length + 20, 5000000, qcovs)))
    return out


def _write(path: Path, lines) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def _results(tmp_path: Path, n_reads: int = 200, seed: int = 1, sample="barcode01",
             taxid=562) -> Path:
    results = tmp_path / "results"
    _write(results / "validation" / "blast" / f"{sample}_taxid{taxid}.blast.tsv",
           _lines(n_reads, seed))
    return results


def _row(sample="barcode01", taxid=562, **over) -> ValidationRow:
    """A BLAST-class row as the Validation view builds it (Task 2)."""
    values = {f.name: None for f in fields(ValidationRow)}
    values.update(
        key=f"{sample}|{taxid}|blast", sample_id=sample, taxid=taxid,
        species="Escherichia coli", method="blast", method_class="blast",
        status="confirmed", status_rank=0, badge="Confirmed",
        explanation="Strong match to reference genome", total_reads=300,
        validated_reads=200, reads_text="200 of 300", percent_validated=66.7,
        percent_validated_text="66.7%", identity_mean=98.0, identity_min=90.0,
        identity_max=100.0, identity_text="98.0%", identity_range_text="90.0-100.0",
        read_alignment=0.95, read_alignment_text="95.0%", reference_accession="",
        genome_breadth=None, coverage_concentrated=False, detail_text="",
        errors=(), store={"coverage_breadth": 0.95})
    values.update(over)
    return ValidationRow(**values)


@pytest.fixture(autouse=True)
def _fresh():
    vr.clear_reads_memo()
    yield
    vr.clear_reads_memo()


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """6,000 reads: more than the 5,000 rows Dash's table holds."""
    return _results(tmp_path_factory.mktemp("reads_big"), n_reads=6000, seed=6000)


def _tsv(results: Path, sample="barcode01", taxid=562) -> Path:
    return results / "validation" / "blast" / f"{sample}_taxid{taxid}.blast.tsv"


def _all_reads(results: Path):
    """Every read's best hit, as the parser deduplicates them."""
    parsed = parse_blast_per_read(_tsv(results), "barcode01", 562, max_rows=sys.maxsize)
    return parsed


# --------------------------------------------------------------------------- #
# Histograms
# --------------------------------------------------------------------------- #

def test_the_histograms_have_30_bins_over_all_reads(big):
    view = vr.gather_reads(row=_row(), main_dir=str(big))
    assert view.state == "ok", view.message
    full = _all_reads(big)
    assert view.total_reads == full["total_reads"] == 6000
    expected = (
        ("Per-read identity", "Identity (%)", full["distributions"]["pident"]),
        ("Per-read alignment length", "Alignment length (bp)", full["distributions"]["length"]),
        ("Per-read bitscore", "Bitscore", full["distributions"]["bitscore"]),
    )
    for hist, (title, x_label, values) in zip(view.histograms, expected):
        assert (hist.title, hist.x_label) == (title, x_label)
        assert len(hist.edges) == 31 and len(hist.counts) == 30
        counts, edges = np.histogram(values, bins=30)
        assert hist.counts == tuple(int(c) for c in counts)
        assert hist.edges == pytest.approx(tuple(float(e) for e in edges))
        assert sum(hist.counts) == 6000, "all reads, not the 5,000 of the table"


def test_a_single_distinct_value_is_one_bin(tmp_path):
    results = tmp_path / "results"
    _write(_tsv(results), ["\t".join(str(v) for v in (
        f"r{i}", "NC_1", 99.0, 500, 0, 0, 1, 500, 1, 500, "1e-50", 900.0, 520, 5000000, 96))
        for i in range(12)])
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    identity = view.histograms[0]
    assert identity.counts == (12,)
    assert identity.edges == (98.5, 99.5)


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def test_the_page_is_dashs_order_and_size(big):
    dash = parse_blast_per_read(_tsv(big), "barcode01", 562)["records"]
    assert len(dash) == 5000
    first = vr.gather_reads(row=_row(), main_dir=str(big))
    assert (first.page.offset, first.page.limit, first.page.total) == (0, 50, 5000)
    assert [dict(r) for r in first.page.rows] == dash[:50]
    assert list(first.page.rows[0]) == ["qseqid", "sseqid", "pident", "length",
                                        "bitscore", "evalue", "qcovs"]
    bitscores = [r["bitscore"] for r in first.page.rows]
    assert bitscores == sorted(bitscores, reverse=True)
    last = vr.gather_reads(row=_row(), main_dir=str(big), offset=4990)
    assert [dict(r) for r in last.page.rows] == dash[4990:]
    assert vr.gather_reads(row=_row(), main_dir=str(big), offset=5000).page.rows == ()
    assert vr.gather_reads(row=_row(), main_dir=str(big), offset=-7).page.offset == 0
    assert first.sampled_note == (
        "Showing the top 5,000 reads by bitscore of 6,000 total (plots use all reads).")


def test_an_uncut_table_has_no_note(tmp_path):
    results = _results(tmp_path, n_reads=120)
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert (view.total_reads, view.page.total, view.sampled_note) == (120, 120, None)
    assert view.key == "barcode01|562|blast" and view.species == "Escherichia coli"


def test_the_top_subjects_are_the_parsers(tmp_path):
    results = _results(tmp_path, n_reads=300)
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    parsed = parse_blast_per_read(_tsv(results), "barcode01", 562)
    assert [dict(s) for s in view.top_subjects] == parsed["top_subjects"]


def test_the_legacy_file_name_is_read(tmp_path):
    results = tmp_path / "results"
    _write(results / "validation" / "blast" / "barcode01_562.blast.tsv", _lines(30, 3))
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert (view.state, view.total_reads) == ("ok", 30)


# --------------------------------------------------------------------------- #
# The confidence call (V3)
# --------------------------------------------------------------------------- #

def test_the_confidence_never_uses_query_coverage(tmp_path):
    results = _results(tmp_path, n_reads=200)
    narrow = vr.gather_reads(row=_row(genome_breadth=0.02, read_alignment=0.95),
                             main_dir=str(results))
    assert "Narrow reference coverage (2%)." in narrow.confidence_reasons
    assert not any("Broad" in r or "95%" in r for r in narrow.confidence_reasons)

    unmeasured = vr.gather_reads(row=_row(genome_breadth=None, read_alignment=0.95),
                                 main_dir=str(results))
    assert NOT_MEASURED_REASON in unmeasured.confidence_reasons
    assert not any("reference coverage (" in r for r in unmeasured.confidence_reasons)

    concentrated = vr.gather_reads(
        row=_row(genome_breadth=0.02, coverage_concentrated=True), main_dir=str(results))
    assert any("Concentrated" in r for r in concentrated.confidence_reasons)
    assert concentrated.confidence_score > narrow.confidence_score


def test_the_confidence_weighs_the_rows_identity_and_the_read_count(tmp_path):
    results = _results(tmp_path, n_reads=200)
    view = vr.gather_reads(row=_row(identity_mean=91.0), main_dir=str(results))
    assert "Moderate sequence identity (91.0%)." in view.confidence_reasons
    # No identity on the row: the mean of the reads' identities, as Dash.
    full = _all_reads(results)
    mean = sum(full["distributions"]["pident"]) / len(full["distributions"]["pident"])
    fallback = vr.gather_reads(row=_row(identity_mean=None), main_dir=str(results))
    assert any(f"({mean:.1f}%)" in r for r in fallback.confidence_reasons)
    assert fallback.confidence_level in ("high", "moderate", "low")


# --------------------------------------------------------------------------- #
# The export (V4)
# --------------------------------------------------------------------------- #

def test_the_export_holds_every_read(big):
    text = vr.reads_tsv(row=_row(), main_dir=str(big))
    lines = text.splitlines()
    assert lines[0] == HEADER
    assert len(lines) == 6001, "every read's best hit, not the 5,000 of the screen"
    full = _all_reads(big)
    assert {line.split("\t")[0] for line in lines[1:]} == {
        r["qseqid"] for r in full["records"]}
    # Dash's rounding: identity, bitscore and query coverage to one decimal.
    first = dict(zip(HEADER.split("\t"), lines[1].split("\t")))
    top = full["records"][0]
    assert first["qseqid"] == top["qseqid"]
    assert float(first["pident"]) == top["pident"] == round(top["pident"], 1)
    assert float(first["bitscore"]) == top["bitscore"]


def test_an_export_without_reads_states_why(tmp_path):
    text = vr.reads_tsv(row=_row(), main_dir=str(tmp_path / "results"))
    assert text.splitlines() == ["state\tmessage", f"no_reads\t{EMPTY_NOTE}"]


# --------------------------------------------------------------------------- #
# The memo (Review Focus 5)
# --------------------------------------------------------------------------- #

def _count_parses():
    return patch.object(vr, "parse_blast_per_read", wraps=parse_blast_per_read)


def test_an_unchanged_tsv_is_parsed_once(tmp_path):
    results = _results(tmp_path, n_reads=200)
    with _count_parses() as spy:
        for offset in (0, 50, 100):
            vr.gather_reads(row=_row(), main_dir=str(results), offset=offset)
        vr.gather_reads(row=_row(identity_mean=91.0, genome_breadth=0.4),
                        main_dir=str(results))
    assert spy.call_count == 1


def test_a_rewritten_tsv_is_parsed_again(tmp_path):
    results = _results(tmp_path, n_reads=200)
    path = _tsv(results)
    before = vr.gather_reads(row=_row(), main_dir=str(results))
    stat = path.stat()
    # Rewritten in place (same inode), a real-time cumulative update.
    with open(path, "w") as fh:
        fh.write("\n".join(_lines(260, seed=2)) + "\n")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert path.stat().st_ino == stat.st_ino
    after = vr.gather_reads(row=_row(), main_dir=str(results))
    assert (before.total_reads, after.total_reads) == (200, 260)

    # Replaced by a file of the same size and the same mtime: a new inode.
    same = path.read_bytes()
    st = path.stat()
    tmp = path.with_suffix(".new")
    tmp.write_bytes(same.replace(b"read_0\t", b"rexd_0\t"))
    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(tmp, path)
    assert path.stat().st_ino != st.st_ino and path.stat().st_size == st.st_size
    replaced = vr.gather_reads(row=_row(), main_dir=str(results), offset=0)
    names = {r["qseqid"] for r in replaced.page.rows} | {
        r["qseqid"] for p in range(0, 260, 50)
        for r in vr.gather_reads(row=_row(), main_dir=str(results), offset=p).page.rows}
    assert "rexd_0" in names and "read_0" not in names
    assert len(vr._parse_memo) == 1, "an earlier version of a file is dropped"


def test_the_memo_holds_at_most_8_files(tmp_path):
    results = tmp_path / "results"
    for taxid in range(1, 11):
        _write(_tsv(results, taxid=taxid), _lines(10, seed=taxid))
        vr.gather_reads(row=_row(taxid=taxid), main_dir=str(results))
    assert len(vr._parse_memo) == 8


def test_a_missing_or_unreadable_tsv_is_a_state(tmp_path, caplog):
    results = tmp_path / "results"
    missing = vr.gather_reads(row=_row(), main_dir=str(results))
    assert (missing.state, missing.message) == ("no_reads", EMPTY_NOTE)
    assert missing.page.rows == () and missing.page.total == 0
    assert all(h.edges == () and h.counts == () for h in missing.histograms)
    assert missing.sampled_note is None and missing.confidence_reasons == ()

    path = _write(_tsv(results), [])
    path.write_text("")
    assert vr.gather_reads(row=_row(), main_dir=str(results)).state == "no_reads"

    path.write_text("not a blast table\n")
    garbled = vr.gather_reads(row=_row(), main_dir=str(results))
    assert garbled.state == "error" and garbled.message.startswith(vr.ERROR_PREFIX)

    _write(path, _lines(20, seed=9))
    os.chmod(path, 0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("running as a user who can read a mode-000 file")
        caplog.set_level(logging.WARNING, logger=vr.__name__)
        caplog.clear()
        with _count_parses() as spy:
            first = vr.gather_reads(row=_row(), main_dir=str(results))
            second = vr.gather_reads(row=_row(), main_dir=str(results))
        assert first.state == second.state == "error"
        assert "PermissionError" in first.message, "the type only (C4)"
        assert str(tmp_path) not in first.message, "no server path in the message"
        assert spy.call_count == 0, "an unreadable file is not handed to the parser"
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1, "an error is logged once per message"
        assert vr._file_key(path) not in vr._parse_memo, "a refused open is never kept"
    finally:
        os.chmod(path, 0o644)
    assert vr.gather_reads(row=_row(), main_dir=str(results)).state == "ok"


def test_a_view_is_plain_data(tmp_path):
    view = vr.gather_reads(row=_row(), main_dir=str(_results(tmp_path, n_reads=60)))
    json.dumps(asdict(view))


def test_memo_is_reset_by_both_paths(tmp_path):
    from scripts.perf import instrument
    results = _results(tmp_path, n_reads=40)
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        vr.gather_reads(row=_row(), main_dir=str(results))
        assert vr._parse_memo
        reset()
        assert not vr._parse_memo, reset


def test_the_view_module_imports_no_web_framework():
    src = Path(vr.__file__).read_text()
    assert "pydantic" not in src and "fastapi" not in src


# --------------------------------------------------------------------------- #
# Fix round 1: I1, I2, I3, M1-M3 (T3-c), T3-d
# --------------------------------------------------------------------------- #

PARSER_LOGGER = "nanometa_live.core.parsers.blast_validation_parser"


def _garble(path: Path, line_no: int = 3) -> None:
    """One non-numeric identity in an otherwise sound table."""
    lines = path.read_text().splitlines()
    cols = lines[line_no].split("\t")
    cols[2] = "not-a-number"
    lines[line_no] = "\t".join(cols)
    path.write_text("\n".join(lines) + "\n")


def test_a_failed_parse_is_remembered_per_file_version(tmp_path, caplog):
    """I1 (T3-a): the parser runs, and logs its ERROR, once per file version."""
    results = _results(tmp_path, n_reads=300)
    path = _tsv(results)
    _garble(path)
    caplog.set_level(logging.DEBUG)
    with _count_parses() as spy:
        views = [vr.gather_reads(row=_row(), main_dir=str(results)) for _ in range(3)]
    assert {v.state for v in views} == {"error"}
    assert spy.call_count == 1
    errors = [r for r in caplog.records
              if r.name == PARSER_LOGGER and r.levelno == logging.ERROR]
    assert len(errors) == 1
    # A changed file is parsed again.
    _write(path, _lines(301, seed=4))
    with _count_parses() as spy:
        assert vr.gather_reads(row=_row(), main_dir=str(results)).state == "ok"
    assert spy.call_count == 1


def test_a_mostly_valid_file_could_not_be_parsed(tmp_path):
    """I3: the reason does not claim the file holds no BLAST rows."""
    results = _results(tmp_path, n_reads=300)
    _garble(_tsv(results))
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert view.message == (
        "The per-read BLAST file could not be read: it could not be parsed as a BLAST table.")


def _subject_lines(n_subjects: int):
    """Reads spread over ``n_subjects`` accessions: subject i holds i + 1
    reads for the first 20, one read each after that."""
    out, read = [], 0
    for s in range(n_subjects):
        for _ in range(s + 1 if s < 20 else 1):
            out.append("\t".join(str(v) for v in (
                f"read_{read}", f"NZ_CP{100000 + s:06d}.1", 97.5, 1500, 3, 0, 1, 1500,
                1, 1500, "1e-90", 2000.0 + read, 1520, 5000000, 98)))
            read += 1
    return out


def test_the_subjects_are_capped_with_their_remainder(tmp_path):
    """I2 (T3-b): 20 subjects by reads, the rest stated in one sentence; the
    agreement is over every subject."""
    results = tmp_path / "results"
    _write(_tsv(results), _subject_lines(800))
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert view.state == "ok"
    assert len(view.top_subjects) == 20 and view.subjects_total == 800
    assert view.top_subjects[0]["reads"] == 20
    # 780 subjects of one read each.
    assert view.subjects_remainder == "780 more subjects hold 780 reads."
    total = 210 + 780
    assert view.total_reads == total
    full = parse_blast_per_read(_tsv(results), "barcode01", 562)
    assert full["subject_agreement"] == pytest.approx(20 / total)
    assert len(json.dumps(asdict(view))) < 32_000


def test_the_remainder_sentence_has_singular_forms(tmp_path):
    assert vr.subjects_remainder_text(1, 1) == "1 more subject holds 1 read."
    assert vr.subjects_remainder_text(2, 1_204) == "2 more subjects hold 1,204 reads."
    assert vr.subjects_remainder_text(0, 0) is None
    results = tmp_path / "results"
    _write(_tsv(results), _subject_lines(20))
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert (view.subjects_total, view.subjects_remainder) == (20, None)


def test_the_subjects_are_json_safe(tmp_path):
    """M3: a subject whose reads carry no identity has a mean of None."""
    results = tmp_path / "results"
    lines = _lines(40, seed=5)
    lines.append("\t".join(str(v) for v in (
        "read_x", "NC_NAN", "nan", 500, 0, 0, 1, 500, 1, 500, "1e-50", 9000.0,
        520, 5000000, 96)))
    _write(_tsv(results), lines)
    view = vr.gather_reads(row=_row(), main_dir=str(results))
    assert view.state == "ok"
    [nan_subject] = [s for s in view.top_subjects if s["sseqid"] == "NC_NAN"]
    assert nan_subject["mean_pident"] is None
    json.dumps(asdict(view), allow_nan=False)


def test_an_unexpected_failure_states_its_type_only(tmp_path, caplog):
    """M2: the response names the exception's type, never its text (which
    may carry a server path); the log keeps the text."""
    results = _results(tmp_path, n_reads=30)
    caplog.set_level(logging.WARNING, logger=vr.__name__)
    with patch.object(vr, "_compact", side_effect=RuntimeError("/srv/secret/path broke")):
        view = vr.gather_reads(row=_row(), main_dir=str(results))
    with patch.object(vr, "_parse", side_effect=RuntimeError("/srv/secret/path broke")):
        tsv = vr.reads_tsv(row=_row(), main_dir=str(results))
    assert view.state == "error"
    assert view.message == vr.ERROR_PREFIX + "RuntimeError."
    assert "/srv/secret" not in view.message and "/srv/secret" not in tsv
    assert "RuntimeError" in tsv
    assert any("/srv/secret/path broke" in r.getMessage() for r in caplog.records)


def test_the_warning_names_the_file_once_per_file(tmp_path, caplog):
    """M1: one WARNING per (file, message), naming the file."""
    results = tmp_path / "results"
    for taxid in (1, 2):
        _write(_tsv(results, taxid=taxid), _lines(30, seed=taxid))
        _garble(_tsv(results, taxid=taxid))
    caplog.set_level(logging.WARNING, logger=vr.__name__)
    for _ in range(2):
        for taxid in (1, 2):
            vr.gather_reads(row=_row(taxid=taxid), main_dir=str(results))
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    for taxid, line in zip((1, 2), warnings):
        assert f"barcode01_taxid{taxid}.blast.tsv" in line


def _coverage_row(sample="barcode01", taxid=562, method="minimap2", **over):
    return _row(sample=sample, taxid=taxid, key=f"{sample}|{taxid}|minimap2",
                method=method, method_class="minimap2" if method == "minimap2" else "blast",
                **over)


def test_the_coverage_row_of_the_same_pair_lends_its_breadth(tmp_path):
    """T3-d: a BLAST row without its own reference coverage takes the one
    minimap2 measured for the same sample and organism."""
    results = _results(tmp_path, n_reads=200)
    blast = _row(genome_breadth=None, read_alignment=0.95)
    mm2 = _coverage_row(genome_breadth=0.62, coverage_concentrated=False)
    other = _coverage_row(taxid=1280, genome_breadth=0.9)
    sibling = vr.coverage_row_for((blast, other, mm2), blast)
    assert sibling is mm2
    view = vr.gather_reads(row=blast, main_dir=str(results), breadth_from=sibling)
    assert "Broad reference coverage (62%, measured by minimap2)." in view.confidence_reasons
    assert NOT_MEASURED_REASON not in view.confidence_reasons

    concentrated = vr.gather_reads(
        row=blast, main_dir=str(results),
        breadth_from=_coverage_row(genome_breadth=0.01, coverage_concentrated=True))
    assert any(r.startswith("Concentrated (amplicon-like) coverage (measured by minimap2):")
               for r in concentrated.confidence_reasons)


def test_without_a_measured_coverage_row_breadth_is_not_measured(tmp_path):
    results = _results(tmp_path, n_reads=200)
    blast = _row(genome_breadth=None)
    unmeasured = _coverage_row(genome_breadth=None)
    assert vr.coverage_row_for((blast, unmeasured), blast) is None
    assert vr.coverage_row_for((blast, _coverage_row(taxid=1280, genome_breadth=0.5)),
                               blast) is None
    assert vr.coverage_row_for((blast,), blast) is None
    view = vr.gather_reads(row=blast, main_dir=str(results),
                           breadth_from=vr.coverage_row_for((blast,), blast))
    assert NOT_MEASURED_REASON in view.confidence_reasons
    # A coverage row of another pair is not used even when handed in.
    stray = vr.gather_reads(row=blast, main_dir=str(results),
                            breadth_from=_coverage_row(taxid=1280, genome_breadth=0.5))
    assert NOT_MEASURED_REASON in stray.confidence_reasons
    # The row's own measured breadth wins and is not attributed.
    own = vr.gather_reads(row=_row(genome_breadth=0.3), main_dir=str(results),
                          breadth_from=_coverage_row(genome_breadth=0.9))
    assert "Partial reference coverage (30%)." in own.confidence_reasons


def test_the_confidence_is_sent_with_dashs_words(tmp_path):
    """Dash writes the level in capitals and the score to two decimals;
    the texts are empty when there is no call."""
    assert vr.confidence_texts("high", 0.867) == ("HIGH", "0.87")
    assert vr.confidence_texts("moderate", 0.5) == ("MODERATE", "0.50")
    assert vr.confidence_texts("", 0.0) == ("", "")
    view = vr.gather_reads(row=_row(genome_breadth=0.5), main_dir=str(_results(tmp_path, n_reads=200)))
    assert view.state == "ok"
    assert (view.confidence_level_text, view.confidence_score_text) == vr.confidence_texts(
        view.confidence_level, view.confidence_score)
    assert view.confidence_level_text == view.confidence_level.upper() != ""


def test_bin_labels_are_written_in_python():
    """Each bin is labelled by its edges, with as many decimals as the bin's
    width needs (at most 3), so the browser draws the labels as sent."""
    assert vr.bin_labels((400.0, 520.0, 640.0)) == ("400-520", "520-640")
    assert vr.bin_labels((90.95, 91.2516666, 91.5533333)) == ("90.95-91.25", "91.25-91.55")
    assert vr.bin_labels((499.5, 500.5)) == ("499.5-500.5",)
    assert vr.bin_labels((1000.0, 1120.0)) == ("1,000-1,120",)
    assert vr.bin_labels((0.0, 0.0001)) == ("0.000-0.000",)
    assert vr.bin_labels(()) == ()


def test_each_histogram_carries_one_label_per_bin(big, tmp_path):
    view = vr.gather_reads(row=_row(), main_dir=str(big))
    for hist in view.histograms:
        assert hist.labels == vr.bin_labels(hist.edges)
        assert len(hist.labels) == len(hist.counts) == 30
    empty = vr.gather_reads(row=_row(), main_dir=str(tmp_path / "none"))
    assert all(h.labels == () for h in empty.histograms)
