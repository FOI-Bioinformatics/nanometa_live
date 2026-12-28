"""The Reports view: what the Reports tab states, decided once in Python.

``gather_reports`` builds the ``ReportsView`` that the API serialises and
that the Dash Reports tab is to render from (plan 3b, Task 11). The oracle
for every case below is the Dash tab itself: ``render_reports_content`` is
called on the same results tree, and each section of what it shows must
equal, text for text in Dash's reading order, what ``_expected_*`` derives
from the view's fields (Dash's headings and column names are the page's
fixed vocabulary, which the React page reproduces in its words file). Tile
titles, the chart's axes and numbers, the decline bars and the MultiQC frame
are compared as well.

Some cases are corrections rather than copies (checklist REP-16, REP-35 to
REP-38): the low-depth override of a produced assembly, the declines beside
a failed assembly, the performance alerts not listed, an unrecognised
decision record and the batches the chart covers. Dash did not show them;
it renders the view since plan 3b Task 11 and shows them, each in the
expected texts below and asserted on its own.
"""

import dataclasses
import json
import os
import time
from unittest.mock import MagicMock

import pytest
from dash.development.base_component import Component

from nanometa_live.app.tabs import reports_helpers, reports_tab
from nanometa_live.core.utils.reports_loader import REPORT_SPECS
from nanometa_live.viewmodels import assembly as av
from nanometa_live.viewmodels import reports as rv
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_reports_helpers import _all_text, _all_titles, _walk

pytestmark = pytest.mark.unit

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
              taxid=4007169, suffix="", **extra):
    name = sample + (f".taxid{taxid}" if taxid else "") + suffix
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


# --------------------------------------------------------------------------- #
# The oracle
# --------------------------------------------------------------------------- #

def _render_dash(monkeypatch, config):
    app = make_callback_app(reports_tab.register_reports_callbacks)
    fn = get_callback_fn(app, "reports-content")
    monkeypatch.setattr(reports_tab, "ctx", MagicMock(triggered_id="tabs"))
    return fn("reports-tab", "fp", 0, config)[0]


def _ordered(node):
    """The texts of a Dash component in reading order (depth first)."""
    if isinstance(node, str):
        return [node.strip()] if node.strip() else []
    if not isinstance(node, Component):
        return []
    children = getattr(node, "children", None)
    if children is None:
        return []
    out = []
    for child in children if isinstance(children, (list, tuple)) else [children]:
        out += _ordered(child)
    return out


def _t(*texts):
    return [t.strip() for t in texts if t and t.strip()]


# What Dash shows, in its order, as a function of the view: each Dash text is
# paired with the field it must equal. The fixed words are Dash's headings.
# The corrections the view carries (REP-16, 35 to 38) are Dash's too.

def _expected_performance(p):
    if p is None:
        return []
    out = ["Live Performance", "(realtime run)"]
    for k in p.kpis:
        out += _t(k.text, k.label)
    out += _t(" ".join(_t(p.batch_reads_window, p.batch_reads_note)))
    if p.alerts or p.alerts_hidden_note:
        out.append("Alerts")
        for a in p.alerts:
            out += _t(a.level_label, a.message)
        out += _t(p.alerts_hidden_note)
    return out


def _expected_taxpasta(t):
    if t is None:
        return []
    out = ["Standardized abundance (taxpasta)", f"- {t.summary}", "Taxon", "Total",
           *t.samples]
    for r in t.taxa:
        out += [r.name, f"{r.total:,}", *(f"{c:,}" for c in r.counts)]
    return out


def _expected_declined(rows):
    out = []
    for d in rows:
        out += _t(d.target, d.reason_label, d.detail)
    return out


def _expected_block(b):
    out = _t(b.target)
    for k in b.kpis:
        out += _t(k.text, k.label)
    out += _t(b.depth_note, b.override_note)
    if not b.contigs:
        return out + [b.contigs_note]
    out += ["Contig", "Length", "Depth", "Circular"]
    for c in b.contigs:
        out += _t(c.name, f"{c.length:,}", c.depth_text, "yes" if c.circular else "no")
    return out


def _expected_assembly(a):
    out = ["Assembly"]
    if a.state == "produced":
        for b in a.assemblies:
            out += _expected_block(b)
        if a.declined:
            out += [a.declined_title] + _expected_declined(a.declined)
        if a.failed_tasks:
            out += [a.failed_title, a.failed_message]
    elif a.state == "declined":
        out += [a.title, a.message] + _expected_declined(a.declined)
    else:
        # The failed state keeps its declines (REP-35).
        out += _t(a.title, a.message)
        if a.declined:
            out += _t(a.declined_title, a.declined_message)
            out += _expected_declined(a.declined)
    if a.unrecognised:
        out += [a.unrecognised_title] + [u.text for u in a.unrecognised]
    return out


def _expected_reports(view):
    out = ["Pipeline Reports"]
    for r in view.pipeline_reports:
        out += [r.label, r.description, "Open" if r.produced else r.label_not_produced]
    return out + _t(view.pipeline_reports_note)


def _of_class(node, name):
    return [n for n in _walk(node) if n.__class__.__name__ == name]


def _assert_non_text_pairs(view, perf, assembly, multiqc):
    if view.performance is not None:
        titles = [getattr(col.children, "title", None) for col in _of_class(perf, "Col")]
        assert [t == rv.ESTIMATE_NOTE for t in titles] == [
            k.estimated for k in view.performance.kpis]
        graphs = _of_class(perf, "Graph")
        if view.performance.batch_reads:
            (graph,) = graphs
            layout = graph.figure.layout
            assert layout.xaxis.title.text == view.performance.batch_axis_label
            assert layout.yaxis.title.text == view.performance.reads_axis_label
            if None not in view.performance.batch_reads:
                assert tuple(graph.figure.data[0].y) == view.performance.batch_reads
        else:
            assert not graphs
    shown = view.assembly.declined      # in every state that lists them
    assert [p.value for p in _of_class(assembly, "Progress")] == [
        d.depth_percent for d in shown if d.depth_percent is not None]
    frames = _of_class(multiqc, "Iframe") if multiqc != "" else []
    # Without an active session the link carries the tab's signed folder
    # after "?" (app/utils/report_route.py); the route is the key's.
    assert [f.src.split("?")[0] for f in frames] == (
        [f"/reports/{view.multiqc_key}"] if view.multiqc_key else [])


def _assert_dash_is_carried(monkeypatch, root, config):
    view = rv.gather_reports(config=config, main_dir=str(root))
    dash = _render_dash(monkeypatch, {**config, "results_output_directory": str(root)})
    perf, taxpasta, assembly, reports, multiqc = dash.children
    assert _ordered(perf) == _expected_performance(view.performance)
    assert _ordered(taxpasta) == _expected_taxpasta(view.taxpasta)
    assert _ordered(assembly) == _expected_assembly(view.assembly)
    assert _ordered(reports) == _expected_reports(view)
    assert _ordered(multiqc) == (["MultiQC (embedded)"] if view.multiqc_key else [])
    _assert_non_text_pairs(view, perf, assembly, multiqc)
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
    assert perf.batch_reads_window == "Batches 1 to 3 of 3"
    assert (perf.batch_axis_label, perf.reads_axis_label) == ("Batch", "Reads (estimated)")
    assert [(a.level, a.level_label) for a in perf.alerts] == [
        ("warning", "WARNING"), ("error", "ERROR"), ("notice", "NOTICE")]


def test_hidden_performance_alerts_are_counted_and_stated(tmp_path, loaders):
    """A correction: Dash drops the alerts past 25 without saying so."""
    _realtime(tmp_path, alerts=[{"level": "info", "message": f"m{i}"} for i in range(30)])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert len(perf.alerts) == rv.PERF_ALERT_CAP == 25
    assert [a.message for a in perf.alerts][-1] == "m24"
    assert perf.alerts_hidden == 5 and perf.alerts_unreadable == 0
    assert perf.alerts_hidden_note == "...and 5 more alerts are not listed."


def test_unreadable_performance_alerts_are_counted_and_stated(tmp_path, loaders):
    _realtime(tmp_path, alerts=[{"level": "info", "message": f"m{i}"} for i in range(30)]
              + ["junk", 7])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert (perf.alerts_hidden, perf.alerts_unreadable) == (5, 2)
    assert perf.alerts_hidden_note == (
        "...and 5 more alerts are not listed. 2 entries of the pipeline's "
        "alert file could not be read.")
    _realtime(tmp_path, alerts=["junk"])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.alerts == () and perf.alerts_unreadable == 1
    assert perf.alerts_hidden_note == (
        "1 entry of the pipeline's alert file could not be read.")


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
    """A correction: Dash's failed card dropped the declined targets, and a
    decline is a result (CLAUDE.md "Assembly, Stage 2")."""
    _marker(tmp_path, "FLYE", "barcode04")
    _decision(tmp_path, "barcode06", shortfall_bases=55679797)
    _decision(tmp_path, "barcode07", reason="no_reads", taxid=None)
    view, dash = _assert_dash_is_carried(monkeypatch, tmp_path, {"enable_assembly": True})
    a = view.assembly
    assert a.state == "failed" and a.title == "Assembly failed"
    assert [d.target for d in a.declined] == ["barcode06, taxid 4007169", "barcode07"]
    assert a.declined_title == "Declined: not enough sequence (2)"
    assert a.declined_message == av.ASSEMBLY_DECLINED_MESSAGE
    assert "barcode06" in _all_text(dash)


def test_declined_message_is_said_once(tmp_path, loaders):
    _decision(tmp_path, "barcode06")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.state == "declined" and a.message == av.ASSEMBLY_DECLINED_MESSAGE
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
    assert len(block.contigs) == av.CONTIG_CAP == 10
    assert block.contigs[0].length == 6500
    assert not any(c.circular for c in block.contigs)  # the circular one is the 12th
    assert [c.circular for c in a.assemblies[1].contigs] == [False, False, True]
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
    """A correction: Dash's produced block did not read the decision record."""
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
    assert flagged.override_note in _all_text(dash)


def test_an_override_without_the_pipelines_text_still_says_fragments(tmp_path, loaders):
    _stats(tmp_path, "barcode05", coverage=40.0)
    _decision(tmp_path, "barcode05", taxid=None, decision="attempt",
              reason="low_depth_override", reason_text="")
    (block,) = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly.assemblies
    assert block.low_depth_override and "fragments" in block.override_note


@pytest.mark.parametrize("decision,reason", [
    ("maybe", "attempt"), ("declined", "too_cold"), ("attempt", "insufficient_depth"),
    ("declined", None)])
def test_an_unrecognised_record_is_stated_never_dropped(tmp_path, loaders, decision, reason):
    """A record outside the closed vocabulary is stated as such, with its
    text, never dropped and never shown as a bare code word."""
    _decision(tmp_path, "barcode06", decision=decision, reason=reason,
              reason_text="Text the pipeline wrote.")
    _decision(tmp_path, "barcode07", reason="no_reads", taxid=None)
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert [d.target for d in a.declined] == ["barcode07"]
    (u,) = a.unrecognised
    assert u.target == "barcode06, taxid 4007169" and u.sample == "barcode06"
    assert u.text == (
        "The assembly record for barcode06, taxid 4007169 is not recognised by "
        f"this version (decision \"{decision}\", reason \"{reason or ''}\"). "
        "Text the pipeline wrote.")
    assert a.unrecognised_title == "Assembly records not recognised (1)"


def test_an_unrecognised_record_without_text_is_still_a_sentence(tmp_path, loaders):
    _decision(tmp_path, "b1", decision="queued", reason="", reason_text="")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.state == "awaiting"
    (u,) = a.unrecognised
    assert u.text.startswith("The assembly record for b1, taxid 4007169 is not recognised")
    assert u.text.endswith(").")


def test_no_unrecognised_record_states_nothing(tmp_path, loaders):
    _decision(tmp_path, "b1")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.unrecognised == () and a.unrecognised_title == ""


def test_an_override_survives_a_later_attempts_record(tmp_path, loaders):
    """In real time each attempt writes its own record
    (``<target>.attempt<N>.assembly_decision.json``) and the stats name no
    attempt: a later non-override record must not remove the note."""
    _stats(tmp_path, "barcode05", coverage=40.0, taxid=263)
    for attempt, reason in ((1, "low_depth_override"), (2, "attempt"), (10, "attempt")):
        _decision(tmp_path, "barcode05", taxid=263, decision="attempt", reason=reason,
                  attempt=attempt, suffix=f".attempt{attempt}",
                  reason_text=f"Attempt {attempt}: contigs will be fragments.")
    (block,) = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly.assemblies
    assert block.low_depth_override is True
    assert block.override_note == "Attempt 1: contigs will be fragments."


def test_the_latest_override_record_gives_the_note(tmp_path, loaders):
    _stats(tmp_path, "barcode05", coverage=40.0)
    for attempt in (2, 10):
        _decision(tmp_path, "barcode05", taxid=None, decision="attempt",
                  reason="low_depth_override", attempt=attempt,
                  suffix=f".attempt{attempt}",
                  reason_text=f"Attempt {attempt}: fragments, not a genome.")
    (block,) = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly.assemblies
    assert block.override_note == "Attempt 10: fragments, not a genome."


def _attempts(root, sample, taxid, attempts, **kw):
    for n in attempts:
        _decision(root, sample, taxid=taxid, attempt=n, suffix=f".attempt{n}",
                  estimated_depth=n / 100, required_depth=30.0, **kw)


def test_a_produced_target_lists_no_earlier_decline(tmp_path, loaders):
    """Real time: declined at attempt 1, assembled at attempt 2. Each attempt
    is built from a superset of the last, so the newer result supersedes."""
    _stats(tmp_path, "barcode05", taxid=263)
    _attempts(tmp_path, "barcode05", 263, [1])
    _decision(tmp_path, "barcode05", taxid=263, decision="attempt", reason="attempt",
              attempt=2, suffix=".attempt2")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.state == "produced"
    assert [b.target for b in a.assemblies] == ["barcode05, taxid 263"]
    assert a.declined == () and a.declined_title == ""


def test_five_declined_attempts_list_the_latest(tmp_path, loaders):
    _attempts(tmp_path, "barcode06", 4007169, [1, 2, 3, 9, 10])
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert a.state == "declined"
    (d,) = a.declined
    assert d.target == "barcode06, taxid 4007169" and d.depth == 0.1


def test_records_without_an_attempt_are_all_kept(tmp_path, loaders):
    _decision(tmp_path, "barcode06", suffix=".a", estimated_depth=0.1)
    _decision(tmp_path, "barcode06", suffix=".b", estimated_depth=0.2)
    _attempts(tmp_path, "barcode06", 4007169, [1, 2])
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert sorted(d.depth for d in a.declined) == [0.02, 0.1, 0.2]


def test_batch_mode_records_are_listed_per_target(tmp_path, loaders):
    """Batch mode writes one record per target (attempt 1, no attempt in
    the file name): every target is listed, as before."""
    _decision(tmp_path, "barcode06", attempt=1)
    _decision(tmp_path, "barcode07", attempt=1, taxid=None, reason="no_reads")
    _decision(tmp_path, "barcode07", attempt=1, taxid=263, reason="no_reference")
    a = rv.gather_reports(config={"enable_assembly": True}, main_dir=str(tmp_path)).assembly
    assert [d.target for d in a.declined] == [
        "barcode06, taxid 4007169", "barcode07", "barcode07, taxid 263"]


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
    assert perf.batch_reads_window == "Batches 346 to 2,345 of 2,345"
    assert perf.batch_reads_note == "At most 2,000 batches are drawn."


def test_the_chart_window_follows_the_sessions_batches(tmp_path, loaders):
    """nanometanf keeps the last 100 trend points (update_cumulative_stats,
    ``max_trend_points = 100``) while ``total_batches`` counts every batch:
    after 250 batches the chart covers batches 151 to 250."""
    _write_json(tmp_path / "realtime_stats" / "cumulative_stats.json", {
        "session_info": {"total_batches": 250}, "totals": {}, "performance": {},
        "trends": {"batch_read_counts": list(range(151, 251))}})
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert [k.text for k in perf.kpis if k.key == "batches"] == ["250"]
    assert perf.first_batch == 151 and perf.batch_reads_dropped == 150
    assert perf.batch_reads_window == "Batches 151 to 250 of 250"
    assert perf.batch_reads_note == (
        "The pipeline's statistics keep the estimated reads of the last "
        "100 batches only.")


@pytest.mark.parametrize("total", [None, "x", 1])
def test_without_a_usable_session_count_the_trend_is_the_window(tmp_path, loaders, total):
    _write_json(tmp_path / "realtime_stats" / "cumulative_stats.json", {
        "session_info": {"total_batches": total}, "trends": {"batch_read_counts": [4, 5]}})
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.first_batch == 1 and perf.batch_reads_dropped == 0
    assert perf.batch_reads_window == "Batches 1 to 2 of 2"
    assert perf.batch_reads_note == ""


def test_batch_reads_under_the_cap_state_nothing(tmp_path, loaders):
    _realtime(tmp_path, batch_reads=[5, 6])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.batch_reads == (5, 6) and perf.first_batch == 1
    assert perf.batch_reads_dropped == 0 and perf.batch_reads_note == ""
    assert perf.batch_reads_window == "Batches 1 to 2 of 2"


def test_no_batch_reads_state_no_window(tmp_path, loaders):
    _realtime(tmp_path, batch_reads=[])
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert perf.batch_reads == () and perf.batch_reads_window == ""
    assert perf.batch_reads_note == "" and perf.batch_reads_dropped == 0


def test_malformed_realtime_stats_do_not_raise(tmp_path, loaders):
    _write_json(tmp_path / "realtime_stats" / "cumulative_stats.json", {
        "performance": [], "totals": "x",
        "trends": {"batch_read_counts": [1, "two", None, 3.6]}})
    _write_json(tmp_path / "realtime_stats" / "alerts.json", {"alerts": ["x", {"level": 3}]})
    perf = rv.gather_reports(config={}, main_dir=str(tmp_path)).performance
    assert [k.text for k in perf.kpis] == ["--"] * 5
    assert all(k.value is None for k in perf.kpis)
    assert perf.batch_reads == (1, None, None, 4)
    assert perf.batch_reads_window == "Batches 1 to 4 of 4"
    assert [(a.level, a.message) for a in perf.alerts] == [("3", "")]
    assert perf.alerts_unreadable == 1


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
    """The constants and decisions moved here. Dash renders the view (plan
    3b, Task 11) and holds no copy: each name is absent from its modules
    or is the view model's own object."""
    for module, owner, names in (
            (reports_helpers, rv, ("ESTIMATE_NOTE", "READS_AXIS_LABEL",
                                   "BATCH_AXIS_LABEL")),
            (reports_helpers, av, ("assembly_coverage", "depth_note",
                                   "declined_target")),
            (reports_tab, av, ("assembly_failed_tasks",)),
            (reports_tab, rv, ("name_by_taxid",))):
        for name in names:
            own = getattr(owner, name)
            assert getattr(module, name, own) is own, name
    for name in ("USABLE_ASSEMBLY_DEPTH", "LOW_COVERAGE_ASSEMBLY",
                 "_assembly_coverage", "_decision_target", "_fmt"):
        assert not hasattr(reports_helpers, name), name
    for private in ("_assembly_failed_tasks", "_name_by_taxid"):
        assert not hasattr(reports_tab, private)


def test_estimate_tiles_in_dash_carry_the_views_note(monkeypatch, tmp_path, loaders):
    _realtime(tmp_path)
    dash = _render_dash(monkeypatch, {"results_output_directory": str(tmp_path)})
    assert _all_titles(dash).count(rv.ESTIMATE_NOTE) == 2


def test_the_depth_bar_tone_is_decided_here():
    """Short of the depth needed is a caution; at or past it plain (Dash's
    green is reserved); no bar, no tone. The browser maps the word."""
    short = av.declined_target({"sample": "b1", "decision": "declined",
                                "reason": "insufficient_depth",
                                "estimated_depth": 1.9, "required_depth": 30.0})
    met = av.declined_target({"sample": "b1", "decision": "declined",
                              "reason": "insufficient_bases",
                              "estimated_depth": 31.0, "required_depth": 30.0})
    none = av.declined_target({"sample": "b1", "decision": "declined",
                               "reason": "no_reads"})
    assert (short.depth_tone, met.depth_tone, none.depth_tone) == ("caution", "neutral", None)
    assert none.depth_percent is None


@pytest.mark.parametrize("assembler", ["flye", "miniasm", None])
def test_the_assemblies_shown_are_what_the_pipeline_wrote_whatever_the_assembler(
        tmp_path, loaders, assembler):
    """REP-34: the card reads the canonical records on disk; the assembler a
    configuration file names (miniasm is no longer offered in the form)
    changes nothing it shows."""
    _stats(tmp_path, "barcode05")
    _decision(tmp_path, "barcode07")
    config = {"enable_assembly": True}
    if assembler:
        config["assembler"] = assembler
    a = rv.gather_reports(config=config, main_dir=str(tmp_path)).assembly
    baseline = rv.gather_reports(config={"enable_assembly": True},
                                 main_dir=str(tmp_path)).assembly
    assert a.state == "produced"
    assert [b.target for b in a.assemblies] == ["barcode05"]
    assert [d.target for d in a.declined] == [d.target for d in baseline.declined]
    assert a == baseline
