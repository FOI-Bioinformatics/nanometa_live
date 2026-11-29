"""The Reports view: what the Reports tab states, decided once in Python.

``gather_reports`` builds the ``ReportsView`` that the API serialises and
that the Dash Reports tab is to render from (plan 3b, Task 11). The oracle
for every case below is the Dash tab itself: ``render_reports_content`` is
called on the same results tree and every text it shows must be a text the
view carries, apart from the fixed headings and column names listed in
``DASH_FIXED_WORDS`` (the page's fixed vocabulary, which the React page
reproduces from Dash in its words file).

One case is a correction rather than a copy: an assembly made with the
low-depth override. The decision record says so, and Dash's produced block
does not read the decision records, so the tab drops the flag the gate
exists to carry (CLAUDE.md "Assembly, Stage 2"). The view carries it.
"""

import dataclasses
import json
import os
import time
from unittest.mock import MagicMock

import pytest

from nanometa_live.app.tabs import reports_helpers, reports_tab
from nanometa_live.core.utils.reports_loader import REPORT_SPECS, set_reports_dir
from nanometa_live.viewmodels import reports as rv
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_reports_helpers import _all_text, _all_titles, _walk

pytestmark = pytest.mark.unit

#: Headings, column names and button words Dash shows whatever the data.
DASH_FIXED_WORDS = {
    "Live Performance", "(realtime run)", "Alerts",
    "Standardized abundance (taxpasta)", "Taxon", "Total",
    "Assembly", "Contig", "Length", "Depth", "Circular",
    "Pipeline Reports", "Open", "MultiQC (embedded)", "yes", "no",
}

DECLINE_REASONS = ("insufficient_depth", "insufficient_bases", "no_reads",
                   "no_reference")


# --------------------------------------------------------------------------- #
# Trees
# --------------------------------------------------------------------------- #

def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _realtime(root, *, batch_reads=(120, 340, 290), alerts=None):
    _write_json(root / "realtime_stats" / "cumulative_stats.json", {
        "session_info": {"total_batches": len(batch_reads)},
        "totals": {"total_estimated_reads": 596019},
        "performance": {"reads_per_second": 168.25, "files_per_second": 0.4,
                        "batches_per_minute": 2.5},
        "trends": {"batch_read_counts": list(batch_reads)},
    })
    _write_json(root / "realtime_stats" / "alerts.json", {"alerts": alerts if alerts is not None else [
        {"level": "warning", "message": "Throughput dropped below 50 reads/s"},
        {"level": "error", "message": "No new files for 10 minutes"},
        {"level": "notice", "message": "An unlisted level"},
    ]})


def _stats(root, sample, *, coverage=40.0, n=3, taxid=None):
    name = sample + (f".taxid{taxid}" if taxid else "")
    _write_json(root / "canonical" / "assembly" / f"{name}.assembly_stats.json", {
        "sample_id": sample,
        "summary": {"total_contigs": n, "total_length": 570013,
                    "largest_contig": 38949, "n50": 12368,
                    "circular_contigs": 1},
        "contigs": [{"name": f"contig_{i}", "length": 1000 + i * 500,
                     "coverage": coverage, "is_circular": i == 0}
                    for i in range(n)],
    })


def _decision(root, sample, *, decision="declined", reason="insufficient_depth",
              taxid=4007169, **extra):
    name = sample + (f".taxid{taxid}" if taxid else "")
    record = {"sample_id": sample, "taxid": taxid, "decision": decision,
              "reason": reason,
              "reason_text": f"Pipeline text for {reason} in {sample}.",
              "low_depth_override": reason == "low_depth_override"}
    record.update(extra)
    _write_json(root / "canonical" / "assembly"
                / f"{name}.assembly_decision.json", record)


def _marker(root, stage, sample):
    _write_json(root / "pipeline_info" / "lost_inputs"
                / f"{stage}.{sample}.abc.json",
                {"stage": stage, "sample": sample, "exit_status": 1,
                 "input_files": [f"/w/{sample}.fastq.gz"]})


def _taxpasta(root):
    tp = root / "taxpasta"
    tp.mkdir(parents=True, exist_ok=True)
    (tp / "barcode14.tsv").write_text("taxonomy_id\tcount\n263\t3554\n1392\t9\n")
    (tp / "barcode15.tsv").write_text("taxonomy_id\tcount\n263\t12\n999\t4\n")
    kr = root / "kraken2"
    kr.mkdir(parents=True, exist_ok=True)
    (kr / "barcode14.kraken2.report.txt").write_text(
        "10.00\t100\t10\tU\t0\tunclassified\n"
        "90.00\t900\t0\tR\t1\troot\n"
        "80.00\t800\t800\tS\t263\t      Francisella tularensis\n"
        "1.00\t9\t9\tS\t1392\t      Bacillus anthracis\n")


def _backdate(root):
    then = time.time() - 60
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (then, then))


@pytest.fixture
def loaders():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()
    set_reports_dir(None)


# --------------------------------------------------------------------------- #
# The oracle
# --------------------------------------------------------------------------- #

def _render_dash(monkeypatch, config):
    app = make_callback_app(reports_tab.register_reports_callbacks)
    fn = get_callback_fn(app, "reports-content")
    monkeypatch.setattr(reports_tab, "ctx", MagicMock(triggered_id="tabs"))
    return fn("reports-tab", "fp", 0, config)


def _dash_texts(component):
    texts = set()
    for node in _walk(component):
        children = getattr(node, "children", None)
        parts = [children] if isinstance(children, str) else (
            [c for c in children if isinstance(c, str)]
            if isinstance(children, (list, tuple)) else [])
        for part in parts:
            part = part.strip()
            if part.startswith("- "):
                part = part[2:]
            if part:
                texts.add(part)
    return texts


def _view_texts(obj):
    """Every text the view carries, integers in the form Dash prints them."""
    out = set()
    if isinstance(obj, str):
        if obj.strip():
            out.add(obj.strip())
    elif isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, int):
        out.add(f"{obj:,}")
    elif dataclasses.is_dataclass(obj):
        for f in dataclasses.fields(obj):
            out |= _view_texts(getattr(obj, f.name))
    elif isinstance(obj, (tuple, list)):
        for item in obj:
            out |= _view_texts(item)
    return out


def _assert_dash_is_carried(monkeypatch, root, config):
    view = rv.gather_reports(config=config, main_dir=str(root))
    dash = _render_dash(monkeypatch, {**config, "results_output_directory": str(root)})
    missing = _dash_texts(dash) - DASH_FIXED_WORDS - _view_texts(view)
    assert not missing, missing
    return view, dash


# --------------------------------------------------------------------------- #
# Oracle cases
# --------------------------------------------------------------------------- #

def test_batch_mode_has_no_performance_card(monkeypatch, tmp_path, loaders):
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    assert view.performance is None
    assert "Live Performance" not in _all_text(dash)


def test_realtime_mode_with_stats(monkeypatch, tmp_path, loaders):
    _realtime(tmp_path)
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    perf = view.performance
    assert [k.key for k in perf.kpis] == [
        "reads_per_second", "files_per_second", "batches_per_minute",
        "estimated_reads", "batches"]
    assert [k.text for k in perf.kpis] == ["168.2/s", "0.4/s", "2.5/min",
                                           "596,019", "3"]
    assert perf.kpis[0].value == 168.25
    assert perf.batch_reads == (120, 340, 290)
    graph = next(n for n in _walk(dash) if n.__class__.__name__ == "Graph")
    assert tuple(graph.figure.data[0].y) == perf.batch_reads
    assert [(a.level, a.level_label) for a in perf.alerts] == [
        ("warning", "WARNING"), ("error", "ERROR"), ("notice", "NOTICE")]


def test_hidden_performance_alerts_are_counted_and_stated(tmp_path, loaders):
    """A correction: Dash drops the alerts past 25 without saying so."""
    _realtime(tmp_path, alerts=[{"level": "info", "message": f"m{i}"} for i in range(30)])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert len(perf.alerts) == rv.PERF_ALERT_CAP == 25
    assert [a.message for a in perf.alerts][-1] == "m24"
    assert perf.alerts_hidden == 5
    assert perf.alerts_hidden_note == "...and 5 more alerts are not listed."


def test_no_alert_hidden_states_nothing(tmp_path, loaders):
    _realtime(tmp_path, alerts=[{"level": "info", "message": f"m{i}"} for i in range(26)])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.alerts_hidden == 1
    assert perf.alerts_hidden_note == "...and 1 more alert is not listed."
    _realtime(tmp_path, alerts=[{"level": "info", "message": "m"}] * 25)
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.alerts_hidden == 0 and perf.alerts_hidden_note == ""


def test_assembly_off(monkeypatch, tmp_path, loaders):
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    assert view.assembly.state == "off"
    assert view.assembly.title == "Assembly not enabled"


def test_assembly_awaiting(monkeypatch, tmp_path, loaders):
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    assert view.assembly.state == "awaiting"
    assert view.assembly.message == "Assembly is enabled; no results yet."


def test_assembly_unknown_when_the_configuration_is_empty(tmp_path, loaders):
    view = rv.gather_reports(config={}, main_dir=str(tmp_path))
    assert view.assembly.state == "unknown"
    assert view.assembly.title == "Not produced"


def test_assembly_failed(monkeypatch, tmp_path, loaders):
    for sample in ("barcode01", "barcode02", "barcode03", "barcode04"):
        _marker(tmp_path, "FLYE", sample)
    _marker(tmp_path, "CHOPPER", "barcode09")
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    a = view.assembly
    assert a.state == "failed" and a.title == "Assembly failed"
    assert a.failed_tasks == ("barcode01", "barcode02", "barcode03", "barcode04")
    assert "4 assembly tasks (barcode01, barcode02, barcode03 +1 more)" in a.message
    assert "barcode09" not in a.message


def test_a_failure_outranks_not_enabled(tmp_path, loaders):
    _marker(tmp_path, "FLYE", "barcode04")
    view = rv.gather_reports(config={"enable_assembly": False}, main_dir=str(tmp_path))
    assert view.assembly.state == "failed"


def test_a_failed_assembly_keeps_its_declines(monkeypatch, tmp_path, loaders):
    """A correction: Dash's failed card drops the declined targets, and a
    decline is a result (CLAUDE.md "Assembly, Stage 2")."""
    _marker(tmp_path, "FLYE", "barcode04")
    _decision(tmp_path, "barcode06", shortfall_bases=55679797)
    _decision(tmp_path, "barcode07", reason="no_reads", taxid=None)
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    a = view.assembly
    assert a.state == "failed" and a.title == "Assembly failed"
    assert [d.target for d in a.declined] == ["barcode06, taxid 4007169", "barcode07"]
    assert a.declined_title == "Declined: not enough sequence (2)"
    assert a.declined_message == rv.ASSEMBLY_DECLINED_MESSAGE
    assert "barcode06" not in _all_text(dash)


def test_declined_message_is_said_once(tmp_path, loaders):
    _decision(tmp_path, "barcode06")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.state == "declined" and a.message == rv.ASSEMBLY_DECLINED_MESSAGE
    assert a.declined_title == "" and a.declined_message == ""


@pytest.mark.parametrize("reason", DECLINE_REASONS)
def test_assembly_declined(monkeypatch, tmp_path, loaders, reason):
    _decision(tmp_path, "barcode06", reason=reason, estimated_depth=0.228,
              required_depth=30.0, shortfall_bases=55679797)
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    a = view.assembly
    assert a.state == "declined"
    assert a.title == "Not enough sequence to assemble"
    (d,) = a.declined
    assert d.reason == reason and d.reason_label == reason.replace("_", " ")
    assert d.target == "barcode06, taxid 4007169"
    assert d.detail.startswith(f"Pipeline text for {reason} in barcode06.")
    assert "About 56 Mb more sequence is needed." in d.detail
    assert d.depth == 0.228 and d.required_depth == 30.0
    assert d.depth_percent == pytest.approx(0.76)


def test_a_decline_whose_text_states_the_shortfall_says_it_once(tmp_path, loaders):
    _decision(tmp_path, "barcode06", reason_text="0.23x; about 56 Mb more.",
              shortfall_bases=55679797)
    (d,) = rv.gather_reports(config={"enable_assembly": True},
                             main_dir=str(tmp_path)).assembly.declined
    assert d.detail == "0.23x; about 56 Mb more."


@pytest.mark.parametrize("reason", ("attempt", "low_depth_override"))
def test_an_attempt_is_not_a_decline(tmp_path, loaders, reason):
    _decision(tmp_path, "b1", decision="attempt", reason=reason)
    view = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path))
    assert view.assembly.state == "awaiting"
    assert view.assembly.declined == ()


@pytest.mark.parametrize("coverage,low", [(4.0, True), (40.0, False)])
def test_assembly_produced(monkeypatch, tmp_path, loaders, coverage, low):
    _stats(tmp_path, "barcode05", coverage=coverage, n=12)
    _stats(tmp_path, "barcode05", coverage=coverage, taxid=263)
    _decision(tmp_path, "barcode07", shortfall_bases=1_000_000)
    _marker(tmp_path, "FLYE", "barcode08")
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    a = view.assembly
    assert a.state == "produced"
    assert [b.target for b in a.assemblies] == ["barcode05", "barcode05, taxid 263"]
    block = a.assemblies[0]
    assert block.median_depth == coverage
    assert [k.label for k in block.kpis] == [
        "Contigs", "Total bp", "Largest bp", "N50", "Circular", "Median depth"]
    assert block.kpis[-1].text == f"{coverage:.0f}x"
    assert len(block.contigs) == rv.CONTIG_CAP == 10
    assert block.contigs[0].length == 6500
    assert ("fragments rather than a genome" in block.depth_note) is low
    assert a.declined_title == "Declined: not enough sequence (1)"
    assert a.failed_tasks == ("barcode08",)
    assert a.failed_message.startswith("1 assembly task (barcode08)")
    assert a.failed_title == "Assembly failed"


def test_missing_depth_is_not_zero(tmp_path, loaders):
    _stats(tmp_path, "barcode05")
    path = tmp_path / "canonical" / "assembly" / "barcode05.assembly_stats.json"
    data = json.loads(path.read_text())
    for c in data["contigs"]:
        c.pop("coverage")
    path.write_text(json.dumps(data))
    (block,) = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly.assemblies
    assert block.median_depth is None and block.kpis[-1].text == "--"
    assert block.depth_note == ""
    assert {c.depth for c in block.contigs} == {None}


def test_a_low_depth_override_artifact_says_fragments(monkeypatch, tmp_path, loaders):
    """A correction: Dash's produced block does not read the decision record."""
    _stats(tmp_path, "barcode05", coverage=40.0, taxid=263)
    _decision(tmp_path, "barcode05", taxid=263, decision="attempt",
              reason="low_depth_override",
              reason_text="Assembling taxid 263 in barcode05 at 0.40 Mb (0.21x) "
                          "because low-depth assembly was allowed. The contigs "
                          "will be fragments, not a genome.")
    _stats(tmp_path, "barcode06", coverage=40.0)
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    flagged, plain = view.assembly.assemblies
    assert flagged.low_depth_override is True
    assert "fragments" in flagged.override_note
    assert plain.low_depth_override is False and plain.override_note == ""
    assert "fragments" not in _all_text(dash)


def test_an_override_without_the_pipelines_text_still_says_fragments(tmp_path, loaders):
    _stats(tmp_path, "barcode05", coverage=40.0)
    _decision(tmp_path, "barcode05", taxid=None, decision="attempt",
              reason="low_depth_override", reason_text="")
    (block,) = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly.assemblies
    assert block.low_depth_override and "fragments" in block.override_note


def test_taxpasta_present(monkeypatch, tmp_path, loaders):
    _taxpasta(tmp_path)
    _backdate(tmp_path)
    view, _ = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    t = view.taxpasta
    assert t.samples == ("barcode14", "barcode15")
    assert [(r.taxid, r.name, r.total, r.counts) for r in t.taxa] == [
        (263, "Francisella tularensis", 3566, (3554, 12)),
        (1392, "Bacillus anthracis", 9, (9, 0)),
        (999, "taxid 999", 4, (0, 4)),
    ]
    assert t.summary == "top 3 taxa across 2 sample(s)"


def test_taxpasta_absent(monkeypatch, tmp_path, loaders):
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    assert view.taxpasta is None
    assert "taxpasta" not in _all_text(dash)


def test_taxpasta_lists_the_top_taxa(tmp_path, loaders):
    tp = tmp_path / "taxpasta"
    tp.mkdir()
    (tp / "s.tsv").write_text("taxonomy_id\tcount\n" + "".join(
        f"{t}\t{t}\n" for t in range(1, 41)))
    t = rv.gather_reports(config={}, main_dir=str(tmp_path)).taxpasta
    assert len(t.taxa) == rv.TAXPASTA_TOP_N == 25
    assert t.taxa[0].taxid == 40


@pytest.mark.parametrize("spec", REPORT_SPECS, ids=lambda s: s["key"])
@pytest.mark.parametrize("produced", [True, False])
def test_each_pipeline_report(monkeypatch, tmp_path, loaders, spec, produced):
    if produced:
        target = tmp_path / spec["glob"].replace("*", "_2026")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<html></html>")
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": False})
    by_key = {r.key: r for r in view.pipeline_reports}
    assert [r.key for r in view.pipeline_reports] == [s["key"] for s in REPORT_SPECS]
    report = by_key[spec["key"]]
    assert report.produced is produced
    assert report.label == spec["label"] and report.description == spec["desc"]
    assert report.label_not_produced == "Not produced"
    assert view.multiqc_key == ("multiqc" if produced and spec["key"] == "multiqc" else None)
    assert (view.pipeline_reports_note == "") is produced
    others = [r for r in view.pipeline_reports if r.key != spec["key"]]
    assert not any(r.produced for r in others)


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #

def _assembly_trees(root):
    """One results folder per assembly state, with its configuration."""
    trees = {}
    for state, config in (("off", {"enable_assembly": False}),
                          ("awaiting", {"enable_assembly": True}),
                          ("unknown", {}), ("failed", {"enable_assembly": True}),
                          ("declined", {"enable_assembly": True}),
                          ("produced", {"enable_assembly": True})):
        d = root / state
        d.mkdir()
        trees[state] = (d, config)
    _marker(trees["failed"][0], "MINIASM", "b1")
    _decision(trees["declined"][0], "b2")
    _stats(trees["produced"][0], "b3")
    return trees


def test_assembly_panel_is_never_empty(tmp_path, loaders):
    """CLAUDE.md "build_assembly_panel never returns the empty string":
    every state has words, and the states read differently."""
    seen = set()
    for state, (root, config) in _assembly_trees(tmp_path).items():
        a = rv.gather_reports(config=config, main_dir=str(root)).assembly
        assert a.state == state
        assert a.title or a.message or a.assemblies, state
        seen.add((a.title, a.message))
    assert len(seen) == 6


def test_estimated_reads_are_labelled(tmp_path, loaders):
    _realtime(tmp_path)
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    estimated = {k.key: k.label for k in perf.kpis if k.estimated}
    assert estimated == {"reads_per_second": "Est. reads/sec",
                         "estimated_reads": "Reads (estimated)"}
    assert perf.estimate_note == rv.ESTIMATE_NOTE
    assert "not counted" in perf.estimate_note
    assert not any("Total reads" == k.label for k in perf.kpis)


def test_batch_reads_are_capped_and_the_cap_is_stated(tmp_path, loaders):
    _realtime(tmp_path, batch_reads=[float(i) for i in range(1, 2346)])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert len(perf.batch_reads) == rv.BATCH_READS_CAP == 2000
    assert perf.batch_reads[0] == 346 and perf.batch_reads[-1] == 2345
    assert all(type(n) is int for n in perf.batch_reads)
    assert perf.batch_reads_dropped == 345 and perf.first_batch == 346
    assert "2,000" in perf.batch_reads_note and "2,345" in perf.batch_reads_note
    assert "345" in perf.batch_reads_note


def test_batch_reads_under_the_cap_state_nothing(tmp_path, loaders):
    _realtime(tmp_path, batch_reads=[5, 6])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.batch_reads == (5, 6) and perf.first_batch == 1
    assert perf.batch_reads_dropped == 0 and perf.batch_reads_note == ""


def test_malformed_realtime_stats_do_not_raise(tmp_path, loaders):
    _write_json(tmp_path / "realtime_stats" / "cumulative_stats.json", {
        "performance": [], "totals": "x",
        "trends": {"batch_read_counts": [1, "two", None, 3.6]}})
    _write_json(tmp_path / "realtime_stats" / "alerts.json", {"alerts": ["x", {"level": 3}]})
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert [k.text for k in perf.kpis] == ["--"] * 5
    assert all(k.value is None for k in perf.kpis)
    assert perf.batch_reads == (1, 4)
    assert [(a.level, a.message) for a in perf.alerts] == [("3", "")]


def test_odd_numbers_in_records_do_not_raise(tmp_path, loaders):
    _write_json(tmp_path / "canonical" / "assembly" / "b1.assembly_stats.json", {
        "sample_id": "b1", "summary": {},
        "contigs": [{"name": "c1", "length": "900", "coverage": "4"}, "junk"]})
    (tmp_path / "canonical" / "assembly" / "b2.assembly_decision.json").write_text(
        '{"sample_id": "b2", "decision": "declined", "reason": "insufficient_depth",'
        ' "estimated_depth": NaN, "required_depth": 30}')
    view = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path))
    (block,) = view.assembly.assemblies
    assert block.contigs[0].depth_text == "4.0x" and block.contigs[0].length == 900
    (declined,) = view.assembly.declined
    assert declined.depth is None and declined.depth_percent is None
    json.dumps(dataclasses.asdict(view), allow_nan=False)


def test_main_dir_is_taken_as_given(tmp_path, loaders):
    (tmp_path / "multiqc").mkdir()
    (tmp_path / "multiqc" / "multiqc_report.html").write_text("x")
    view = rv.gather_reports(config={"results_output_directory": str(tmp_path)},
                             main_dir="")
    assert view.multiqc_key is None
    assert not any(r.produced for r in view.pipeline_reports)
    assert view.performance is None and view.taxpasta is None


def test_report_keys_are_names_not_paths():
    keys = [r.key for r in rv.gather_reports(config={}, main_dir="").pipeline_reports]
    assert keys == list(rv.PIPELINE_REPORT_KEYS)
    for key in keys:
        assert key.replace("_", "").isalpha() and key.islower(), key


def test_the_view_is_json_safe(tmp_path, loaders):
    _realtime(tmp_path)
    _taxpasta(tmp_path)
    _stats(tmp_path, "b1", coverage=4.0)
    _decision(tmp_path, "b2")
    _backdate(tmp_path)
    view = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path))
    json.dumps(dataclasses.asdict(view), allow_nan=False)


def test_dash_reads_the_one_definition():
    """The constants and decisions moved here; Dash imports them."""
    assert reports_helpers.ESTIMATE_NOTE is rv.ESTIMATE_NOTE
    assert reports_helpers.assembly_coverage is rv.assembly_coverage
    assert reports_helpers.depth_note is rv.depth_note
    assert reports_helpers.declined_target is rv.declined_target
    assert reports_tab.assembly_failed_tasks is rv.assembly_failed_tasks
    assert reports_tab.name_by_taxid is rv.name_by_taxid
    for name in ("USABLE_ASSEMBLY_DEPTH", "LOW_COVERAGE_ASSEMBLY",
                 "_assembly_coverage", "_decision_target", "_fmt"):
        assert not hasattr(reports_helpers, name), name
    for private in ("_assembly_failed_tasks", "_name_by_taxid"):
        assert not hasattr(reports_tab, private)


def test_estimate_tiles_in_dash_carry_the_views_note(monkeypatch, tmp_path, loaders):
    _realtime(tmp_path)
    dash = _render_dash(monkeypatch, {"results_output_directory": str(tmp_path)})
    assert _all_titles(dash).count(rv.ESTIMATE_NOTE) == 2
