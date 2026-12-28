"""Write the API response fixtures to tests/fixtures/api/.

Each fixture is the JSON body of one endpoint, built through the real view
models and response models, so the React client is tested against what Python
produces. No verdict, header, attribution or readiness text is written here:
every such string comes out of the functions that produce it in the running
application. The functions that read the results tree are given constructed
inputs (``unittest.mock.patch`` on the names ``gather_verdict`` and
``gather_alert_panel`` call), and the rest run unchanged.

The output is deterministic: epoch 7, results directory ``/results/demo``, a
fixed readiness timestamp, and no path of the machine that ran the script.

    python scripts/dump_api_fixtures.py           # write the files
    python scripts/dump_api_fixtures.py --check   # exit 1 when they differ

The ``rules`` group is not a set of responses. Each file lists inputs of a
rule that the browser also applies (which loaded organism rows pass the view
filters; how an age is written; the Genome Coverage numbers a URL gives and
which the browser applies) and the answers Python gives, so that the
TypeScript implementation can be held to every case.

Run it after changing a response model, a view model or a state's wording,
review the difference and commit the files with the change;
tests/test_api_fixtures.py fails while the two disagree.
"""

import contextlib
import dataclasses
import itertools
import json
import logging
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "tests" / "fixtures" / "api"

EPOCH = 7
RESULTS_DIR = "/results/demo"
#: Seconds since the epoch written into every computed readiness state.
READINESS_COMPUTED_AT = 1790000000.0
#: ``SamplesResponse.server_time`` of the sample fixtures; each sample's
#: ``last_data_at`` is this minus an age chosen to fall in each age band.
SAMPLES_SERVER_TIME = 1790000000.0
#: When the acknowledgement fixtures are read (the day of the server time).
ACK_NOW = datetime(2026, 9, 21, 15, 0, tzinfo=timezone.utc)
GROUPS = ("verdict", "alerts", "acknowledge_changed", "acknowledge_refusal",
          "run_status", "samples", "readiness",
          "organisms", "dashboard", "dashboard_samples", "notices",
          "pathogen_report", "reports", "qc", "qc_samples", "qc_charts",
          "taxonomy", "validation", "validation_reads", "validation_coverage",
          "validation_coverage_detail", "validation_consensus",
          "run_control", "jobs", "rules", "configuration", "config_presets",
          "exports", "watchlist", "watchlist_entries", "watchlist_changed",
          "watchlist_refusal", "watchlist_job_started",
          "watchlist_job_refusal", "watchlist_lookup", "preparation",
          "preparation_refusal", "preparation_job_started",
          "preparation_changed", "preparation_unrecognised", "deployment",
          "deployment_defaults", "deployment_estimate", "deployment_refusal",
          "deployment_job_started", "deployment_detail", "on_demand",
          "on_demand_refusal", "on_demand_job_started", "on_demand_result")

#: A configuration with a watchlist loaded and the run's own read floor.
CONFIG: Dict[str, Any] = {"analysis_name": "demo",
                          "blast_validation": True,
                          "min_reads_for_validation": 10}


def _ensure_path() -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


# --------------------------------------------------------------------------- #
# Verdict
# --------------------------------------------------------------------------- #

@dataclass
class Case:
    """The inputs of one ``gather_verdict`` call, as constructed data."""
    status: Dict[str, Any] = field(default_factory=dict)
    has_config: bool = True
    #: "present" (a directory), "absent" (never created) or "lost" (read
    #: before in this session and gone now).
    results_dir: str = "present"
    dangerous: List[Dict[str, Any]] = field(default_factory=list)
    subthreshold: List[Dict[str, Any]] = field(default_factory=list)
    n_watched: int = 5
    total_reads: Optional[int] = 34096
    empty_report: bool = False
    unreadable: List[Tuple[str, str]] = field(default_factory=list)
    #: Report taxid -> per-sample rows (``reads``, ``abundance`` ...).
    samples: Dict[int, List[Dict[str, Any]]] = field(default_factory=dict)
    all_samples: List[str] = field(default_factory=list)
    unmeasured: List[str] = field(default_factory=list)


def hit(i: int, level: str, reads: int, **extra: Any) -> Dict[str, Any]:
    """One watchlist hit as the matcher returns it."""
    base = {
        "name": f"Organism {i:03d}", "common_name": f"common name {i}",
        "taxid": 100000 + i, "detected_taxid": 100000 + i, "reads": reads,
        "abundance": round(reads / 340.96, 2), "threat_level": level,
        "threshold": 100, "action_required": None, "ambiguous_with": [],
    }
    base.update(extra)
    return base


def row(sample: str, reads: int, total: int = 12000,
        control: bool = False) -> Dict[str, Any]:
    return {"sample": sample, "reads": reads,
            "abundance": round(reads / total * 100, 2),
            "is_negative_control": control}


def _watched(n: int) -> List[Dict[str, Any]]:
    return [{"alert_threshold": 100} for _ in range(n)]


@contextlib.contextmanager
def _patched_loaders(case: Case, main_dir: str) -> Iterator[None]:
    """Give ``gather_verdict`` the case's inputs instead of a results tree."""
    import pandas as pd

    from nanometa_live.core.utils.classification_loaders import (
        UnreadableReport)
    frame = pd.DataFrame() if case.empty_report else pd.DataFrame(
        {"taxid": [1], "reads": [1]})
    issues = tuple(UnreadableReport(
        path=f"{RESULTS_DIR}/kraken2/{s}.kraken2.report.txt",
        sample=s, reason=r) for s, r in case.unreadable)
    classified = case.total_reads or 0
    target = "nanometa_live.viewmodels.verdict."
    with contextlib.ExitStack() as stack:
        def swap(name, value):
            stack.enter_context(patch(target + name, value))
        swap("resolve_outdir_for_fingerprint", lambda config: main_dir)
        swap("load_kraken_data", lambda *a, **k: frame)
        swap("unreadable_reports_of", lambda f: issues)
        swap("_species_discovery_df", lambda df: df)
        swap("_species_df_to_organisms", lambda df: [{"taxid": 1}])
        swap("_get_active_watchlist_entries",
             lambda config: _watched(case.n_watched))
        swap("get_classification_stats",
             lambda df: (classified, 0, 100.0))
        swap("_check_pathogens_both",
             lambda organisms, config: (list(case.dangerous),
                                        list(case.subthreshold)))
        swap("resolve_samples", lambda d, s: list(case.all_samples))
        swap("get_per_sample_organisms_cached",
             lambda d, s, c: case.samples)
        swap("augment_attribution_for_unresolved",
             lambda d, s, det, mapping, c: mapping)
        swap("unmeasured_samples", lambda d, s, c: list(case.unmeasured))
        swap("stale_sample_count", lambda d: 0)
        swap("batch_progress_verdict_clause", lambda d: None)
        yield


def gather(case: Case, root: Path):
    """The real ``gather_verdict`` on the case; returns (result, config)."""
    from nanometa_live.viewmodels.verdict import gather_verdict

    present = root / "verdict_dir"
    present.mkdir(exist_ok=True)
    main_dir = {"present": str(present),
                "absent": str(root / "never_created"),
                "lost": str(root / "gone")}[case.results_dir]
    config = dict(CONFIG) if case.has_config else None
    with _patched_loaders(case, main_dir):
        result = gather_verdict(
            config=config, status=case.status,
            dir_seen=case.results_dir == "lost",
            validation_has_results=True,
            available_samples=list(case.all_samples),
            load_error_log_level=logging.DEBUG)
    return result, config


def _critical_case(**overrides: Any) -> Case:
    """One critical hit carried by two samples, deep enough to be trusted."""
    h = hit(1, "critical", 5400, name="Francisella tularensis",
            common_name="Tularemia")
    case = Case(
        status={"running": False, "completed": True,
                "pipeline_status": "completed"},
        dangerous=[h],
        samples={h["detected_taxid"]: [row("barcode03", 3900),
                                       row("barcode07", 1500)]},
        all_samples=["barcode03", "barcode07", "barcode11"])
    return dataclasses.replace(case, **overrides)


def _many_case() -> Case:
    """Twelve named detections: six critical and six high."""
    levels = ["critical"] * 6 + ["high"] * 6
    hits = [hit(i, lv, 9000 - 400 * i) for i, lv in enumerate(levels)]
    samples = {h["detected_taxid"]: [row("barcode03", h["reads"] - 300),
                                     row("barcode07", 300)] for h in hits}
    return Case(dangerous=hits, samples=samples,
                all_samples=["barcode03", "barcode07"], n_watched=40)


def _empty_report_reason() -> str:
    """What the report parser says of a settled, empty report.

    Taken from the parser itself, on a real empty file left alone for longer
    than the stability window, so that the fixtures carry wording the
    running application produces.
    """
    import time

    from nanometa_live.core.utils.classification_loaders import (
        _parse_kraken2_report_uncached)
    with tempfile.TemporaryDirectory(prefix="nm-fixtures-") as tmp:
        report = os.path.join(tmp, "barcode03.kraken2.report.txt")
        open(report, "wb").close()
        settled = time.time() - 60
        os.utime(report, (settled, settled))
        reasons: List[str] = []
        _parse_kraken2_report_uncached(report, failure=reasons)
    if len(reasons) != 1:
        raise RuntimeError(f"expected one reason for an empty report, "
                           f"got {reasons!r}")
    return reasons[0]


def verdict_cases() -> Dict[str, Case]:
    empty = _empty_report_reason()
    with_control = _critical_case()
    ctrl = with_control.dangerous[0]
    ambiguous = hit(2, "critical", 800, name="Burkholderia mallei",
                    common_name="Glanders",
                    ambiguous_with=["Burkholderia pseudomallei"])
    unresolved = hit(3, "high", 240, name="Bacillus anthracis",
                     common_name="Anthrax")
    shallow = _critical_case(total_reads=8)
    return {
        "standby": Case(has_config=False),
        "screening": Case(status={"running": True}, empty_report=True,
                          total_reads=None),
        "all_clear": Case(status={"running": False, "completed": True},
                          total_reads=34096),
        "all_clear_stopped_run": Case(status={
            "running": False, "stopped_run": True, "stop_reason": "operator",
            "files_processed": 14}),
        "monitoring": Case(subthreshold=[hit(4, "moderate", 12)]),
        "not_screened": Case(n_watched=0),
        "insufficient_reads": Case(total_reads=4),
        "action_required": _critical_case(),
        "action_required_shallow": shallow,
        "action_required_negative_control": dataclasses.replace(
            with_control, samples={ctrl["detected_taxid"]: [
                row("barcode03", 5400), row("barcode16", 6, control=True)]},
            all_samples=["barcode03", "barcode16"]),
        "action_required_ambiguous": Case(
            dangerous=[ambiguous],
            samples={ambiguous["detected_taxid"]: [row("barcode05", 800)]},
            all_samples=["barcode05"]),
        "action_required_attribution_failed": Case(
            dangerous=[unresolved], samples={},
            all_samples=["barcode01", "barcode02"]),
        "action_required_unreadable_reports": dataclasses.replace(
            _critical_case(),
            unreadable=[("barcode11", empty), ("barcode12", empty)],
            unmeasured=["barcode05"]),
        "action_required_many": _many_case(),
        "pipeline_error": Case(
            status={"running": False, "pipeline_status": "error",
                    "errors": ["KRAKEN2_KRAKEN2 (barcode03) failed with "
                               "exit status 137"]},
            empty_report=True, total_reads=None),
        "results_unavailable": Case(results_dir="lost"),
        "results_unreadable": Case(
            status={"running": True}, empty_report=True, total_reads=None,
            unreadable=[("barcode03", empty)]),
    }


def ack_log(*acknowledged: Tuple[Any, int], error: Optional[str] = None):
    """A run's log with one line per (``ActionHit``, reads), each made at
    14:32 on the fixtures' day (``ACK_NOW``); ``error`` for one that could
    not be read."""
    from nanometa_live.core.workflow.acknowledgements import (
        AckLog, Acknowledgement)
    return AckLog(records=tuple(
        Acknowledgement(time=ACK_NOW.replace(hour=14, minute=32),
                        name=h.name, taxid=h.identity[0],
                        db_taxid=h.identity[1], threat_level=h.threat_level,
                        reads=reads, made_in="v2")
        for h, reads in acknowledged), skipped=0, error=error)


def _panel_of_hits(result):
    from nanometa_live.viewmodels.alerts import build_alert_panel
    return build_alert_panel([dict(h) for h in result.dangerous or ()], {},
                             None)


def verdict_response(result, log=None) -> Dict[str, Any]:
    """``log``: the run's acknowledgements, an empty log without one."""
    from nanometa_live.api.models import VerdictResponse, VerdictView
    from nanometa_live.viewmodels.acknowledgements import summary_line
    view = VerdictView.from_result(result)
    line = (summary_line(_panel_of_hits(result), log or ack_log())
            if view.state == "ACTION_REQUIRED" else None)
    return VerdictResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR, verdict=view,
        acknowledgements=line).model_dump(mode="json")


def verdict_fixtures(root: Path) -> Dict[str, dict]:
    out = {f"verdict.{name}": verdict_response(gather(case, root)[0])
           for name, case in verdict_cases().items()}
    # What the verdict states of its acknowledgements; "action_required" has
    # none yet.
    result = gather(_many_case(), root)[0]
    first, second, third = _panel_of_hits(result).action_hits[:3]
    out["verdict.action_required_acknowledged"] = verdict_response(
        result, ack_log((first, first.reads), (second, second.reads),
                        (third, third.reads - 1)))
    out["verdict.action_required_acknowledgements_unreadable"] = (
        verdict_response(result, ack_log(error="PermissionError")))
    return out


# --------------------------------------------------------------------------- #
# Alerts
# --------------------------------------------------------------------------- #

def _write_validation(results: Path, rows: Dict[str, Dict[int, str]]) -> None:
    """A ``validation_results.json`` with one confirmed pair per entry."""
    payload: Dict[str, Any] = {
        "pipeline_version": "1.12.0dev", "validation_method": "blast",
        "results": {}}
    for sample, by_taxid in rows.items():
        payload["results"][sample] = {str(t): {
            "taxid": t, "species": name, "validation_method": "blast",
            "kraken_reads": 100, "extracted_reads": 100,
            "validated_reads": 92, "blast_hits": 92, "hit_rate": 0.92,
            "avg_identity": 96.4, "avg_coverage": 0.85,
            "validation_status": "confirmed"}
            for t, name in by_taxid.items()}
    target = results / "validation"
    target.mkdir(parents=True, exist_ok=True)
    (target / "validation_results.json").write_text(json.dumps(payload))


def alert_panel_for(case: Case, root: Path, *, name: str,
                    fail: Optional[str] = None):
    """The real ``gather_alert_panel`` for the hits the verdict decided on."""
    from nanometa_live.viewmodels import alerts

    result, config = gather(case, root)
    results_dir = root / name
    results_dir.mkdir(exist_ok=True)
    result = dataclasses.replace(result, main_dir=str(results_dir))
    if fail == "attribution":
        def broken(*a, **k):
            raise OSError("per-sample reports are not readable")
        attribute = patch.object(alerts, "_attribution_for_hits", broken)
    elif fail == "build":
        attribute = patch.object(alerts, "build_alert_panel",
                                 _raise_build_error)
    else:
        attribute = patch.object(
            alerts, "_attribution_for_hits",
            lambda main_dir, samples, cfg, hits: case.samples)
    with attribute:
        panel = alerts.gather_alert_panel(
            result, config, case.all_samples,
            error_log_level=logging.DEBUG)
    return panel, results_dir


def _raise_build_error(*args: Any, **kwargs: Any):
    raise ValueError("a hit has no threat level")


def alerts_response(panel, log=None) -> Dict[str, Any]:
    """``log``: the run's acknowledgements, an empty log without one."""
    from nanometa_live.api.models import AlertPanelView, AlertsResponse
    return AlertsResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        panel=AlertPanelView.from_panel(
            panel, log=log or ack_log(), now=ACK_NOW)).model_dump(mode="json")


def _mixed_case() -> Case:
    critical = hit(1, "critical", 5400, name="Francisella tularensis",
                   common_name="Tularemia")
    high = hit(2, "high", 800, name="Burkholderia mallei",
               common_name="Glanders",
               ambiguous_with=["Burkholderia pseudomallei"])
    moderate = hit(3, "moderate", 310, name="Escherichia coli",
                   common_name="E. coli", action_required=None)
    samples = {
        critical["detected_taxid"]: [row("barcode03", 3900),
                                     row("barcode07", 1500),
                                     row("barcode16", 6, control=True)],
        high["detected_taxid"]: [row("barcode05", 800)],
        moderate["detected_taxid"]: [row("barcode01", 190),
                                     row("barcode02", 120)],
    }
    return Case(dangerous=[critical, high, moderate], samples=samples,
                all_samples=["barcode01", "barcode02", "barcode03",
                             "barcode05", "barcode07", "barcode16"])


def _capped_case() -> Case:
    """129 hits, each carried by 96 samples (the scale of the size budget)."""
    levels = ["critical"] * 10 + ["high"] * 40 + ["moderate"] * 79
    hits = [hit(i, lv, 6000 - 40 * i) for i, lv in enumerate(levels)]
    names = [f"barcode{n:02d}" for n in range(1, 97)]
    samples = {h["detected_taxid"]: [
        row(s, max(1, h["reads"] - 7 * k), 96000)
        for k, s in enumerate(names)] for h in hits}
    return Case(dangerous=hits, samples=samples, all_samples=names,
                n_watched=129)


def alert_fixtures(root: Path) -> Dict[str, dict]:
    out: Dict[str, dict] = {}

    def add(name: str, case: Case, **kw: Any) -> Path:
        panel, results_dir = alert_panel_for(case, root, name=name, **kw)
        out[f"alerts.{name}"] = alerts_response(panel)
        return results_dir

    add("empty", Case())
    add("one_critical", _critical_case())
    add("mixed_tiers", _mixed_case())

    validated = _critical_case()
    taxid = validated.dangerous[0]["taxid"]
    path = root / "validated"
    path.mkdir(exist_ok=True)
    _write_validation(path, {"barcode03": {taxid: "Francisella tularensis"}})
    add("validated", validated)

    pending = _critical_case()
    other = root / "validation_pending"
    other.mkdir(exist_ok=True)
    _write_validation(other, {"barcode03": {562: "Escherichia coli"}})
    add("validation_pending", pending)

    add("capped_129", _capped_case())
    add("panel_error", _mixed_case(), fail="build")
    add("attribution_error", _mixed_case(), fail="attribution")

    # One panel with each thing a card states of an acknowledgement: one
    # acknowledged, one with more reads since, one below ACTION REQUIRED.
    # "mixed_tiers" has none acknowledged.
    panel, _ = alert_panel_for(_mixed_case(), root, name="acknowledged")
    critical, high = panel.action_hits
    out["alerts.acknowledged"] = alerts_response(panel, ack_log(
        (critical, critical.reads), (high, high.reads)))
    out["alerts.more_reads_since"] = alerts_response(panel, ack_log(
        (critical, critical.reads), (high, high.reads - 160)))
    out["alerts.acknowledgements_unreadable"] = alerts_response(
        panel, ack_log(error="PermissionError"))
    return out


def acknowledge_fixtures() -> Dict[str, dict]:
    """The answers of ``POST /alerts/acknowledge``: 200
    (``acknowledge_changed``) and each 409 (``acknowledge_refusal``), in the
    sentences ``acknowledge`` gives."""
    import errno

    from nanometa_live.api.models import AckChanged, AckRefusal
    from nanometa_live.core.workflow import acknowledgements as store
    from nanometa_live.viewmodels import acknowledgements as va
    from nanometa_live.viewmodels.alerts import (
        EMPTY_ALERT_PANEL, build_alert_panel)

    hits = _mixed_case().dangerous
    panel = build_alert_panel([dict(h) for h in hits], {}, None)
    hit = panel.action_hits[0]
    below = next(c for c in panel.cards if c.identity not in
                 {h.identity for h in panel.action_hits})

    def answer(folder: str, **changed: Any):
        asked = dict(results_dir=folder, shown_dir=folder,
                     identity=hit.identity, reads=hit.reads, panel=panel,
                     made_in="v2", verdict_state="ACTION_REQUIRED",
                     total_reads=34096)
        return va.acknowledge(**{**asked, **changed})

    def full(*args: Any, **kwargs: Any):
        raise OSError(errno.ENOSPC, "No space left on device")

    with tempfile.TemporaryDirectory(prefix="nm-fixtures-") as folder, \
            patch.object(va, "logger"):
        outcomes = [
            answer(folder), answer(folder),
            answer(folder, identity=None),
            answer(folder, shown_dir=RESULTS_DIR),
            answer(folder, identity=below.identity),
            answer(folder, reads=hit.reads + 1),
            answer(folder, panel=EMPTY_ALERT_PANEL, total_reads=None,
                   verdict_state="RESULTS_UNAVAILABLE"),
            va.starting_refusal(None, "start")]
        with patch.object(store, "_write", full):
            # A folder of its own: in this one the alert is recorded already.
            fresh = tempfile.mkdtemp(dir=folder)
            outcomes.append(answer(fresh, shown_dir=fresh))
    return {
        f"acknowledge_{'changed' if o.ok else 'refusal'}.{o.code}": (
            AckChanged(sentence=o.sentence) if o.ok else
            AckRefusal(code=o.code, title=va.NOT_RECORDED, detail=o.sentence)
        ).model_dump(mode="json") for o in outcomes}


# --------------------------------------------------------------------------- #
# Run status
# --------------------------------------------------------------------------- #

#: The start of the fixtures' runs: 1 h 13 min 20 s before ``SAMPLES_SERVER_TIME``
#: (2026-09-21 14:13:20 UTC), the server time the run status fixtures carry, so
#: that a running clock computed from the two is a duration of the run.
STARTED_AT = "2026-09-21T13:00:00"


def _write_chunk_plan(results: Path) -> None:
    """A chunk plan of four barcodes, two finished, one running, one waiting."""
    plan = {f"barcode{n:02d}": {"files": 8, "chunks": 3} for n in range(1, 5)}
    info = results / "pipeline_info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "batch_chunk_plan.json").write_text(json.dumps(plan))
    for sample, done in {"barcode01": 3, "barcode02": 3, "barcode03": 1}.items():
        reports = results / "kraken2" / sample / "batch_reports"
        reports.mkdir(parents=True, exist_ok=True)
        for b in range(1, done + 1):
            (reports / f"batch_{b}.kraken2.report.txt").write_text("x")


def _write_run_metadata(results: Path) -> None:
    (results / ".nanometa.run.json").write_text(json.dumps({
        "written_at": "2026-11-27T08:00:00",
        "final_status": "completed",
        "ended_at": "2026-11-27T09:12:00",
    }))


def _readiness_for(config: Optional[Dict[str, Any]], state: Dict[str, Any]):
    """The readiness service's snapshot of ``state``, checked for
    ``config`` with an empty watchlist."""
    from nanometa_live.viewmodels.readiness import (
        ReadinessSnapshot, readiness_fingerprint)
    return ReadinessSnapshot(state=state, ts=READINESS_COMPUTED_AT,
                             checked=True,
                             fingerprint=readiness_fingerprint(config, []))


def run_status_response(status: Dict[str, Any],
                        config: Dict[str, Any],
                        throughput=None, readiness=None) -> Dict[str, Any]:
    """The body of ``/run/status``. The controls are decided with a passing
    readiness result for ``config`` unless ``readiness`` is given."""
    from nanometa_live.api.app import _lenient_run_status
    from nanometa_live.api.models import (
        HeaderStatusView, RunControlsView, RunStatusResponse,
        ThroughputViewModel)
    from nanometa_live.viewmodels.run import header_status, resolve_run_state
    from nanometa_live.viewmodels.run_control import run_controls
    from nanometa_live.viewmodels.throughput import IDLE_VIEW
    if readiness is None:
        readiness = _readiness_for(config, RUN_CONTROL_READY)
    return RunStatusResponse(
        epoch=EPOCH, run=resolve_run_state(config, status),
        header=HeaderStatusView.from_status(header_status(
            status, config, include_last_update=False)),
        status=_lenient_run_status(status),
        server_time=SAMPLES_SERVER_TIME,
        # Most fixtures hold the first tick's tile; the throughput cases
        # advance a buffer on a fixed clock (``_throughput_view``).
        throughput=ThroughputViewModel.from_view(throughput or IDLE_VIEW),
        controls=RunControlsView.from_controls(run_controls(
            config=config, status=status, readiness=readiness, entries=[])),
        offline=bool(config.get("offline_mode")),
    ).model_dump(mode="json")


def _throughput_view(stalled: bool):
    """The tile after a buffer was advanced on a fixed clock ending at
    ``SAMPLES_SERVER_TIME``: 500 reads and 5 files every 10 s, then, when
    ``stalled``, no progress for 192 s."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    end = SAMPLES_SERVER_TIME
    start = end - (40 + 192 if stalled else 40)
    for i in range(5):
        buf.advance({"running": True, "files_processed": 5 * i},
                    start + 10 * i, "/results/demo", total_reads=500 * i)
    if stalled:
        buf.advance({"running": True, "files_processed": 20}, end,
                    "/results/demo", total_reads=2000)
    return buf.view(end)


def run_status_fixtures(root: Path) -> Dict[str, dict]:
    from nanometa_live.core.workflow.backend_manager import BackendManager

    def folder(name: str) -> Path:
        path = root / name
        path.mkdir(exist_ok=True)
        return path

    def cfg(path: Path, mode: str = "batch") -> Dict[str, Any]:
        return {"results_output_directory": str(path),
                "processing_mode": mode}

    idle = {"running": False, "pipeline_status": "stopped",
            "completed": False, "stopped_run": False, "errors": []}
    batch_dir = folder("rs_batch")
    _write_chunk_plan(batch_dir)
    previous_dir = folder("rs_previous")
    _write_run_metadata(previous_dir)
    cases = {
        "standby": (idle, cfg(folder("rs_standby"))),
        "starting": (BackendManager.launch_in_flight_status(
            {**idle, "files_waiting": 0, "files_processed": 0}, STARTED_AT),
            cfg(folder("rs_starting"))),
        "running_batch": ({
            "running": True, "pipeline_status": "running",
            "start_time": STARTED_AT, "files_waiting": 24,
            "files_processed": 9, "processes_failed": 0, "errors": []},
            cfg(batch_dir)),
        "running_realtime": ({
            "running": True, "pipeline_status": "running",
            "start_time": STARTED_AT, "files_waiting": 31,
            "files_processed": 28, "processes_failed": 1, "errors": []},
            cfg(folder("rs_realtime"), "realtime")),
        "error": ({
            "running": False, "pipeline_status": "error",
            "errors": ["KRAKEN2_KRAKEN2 (barcode03) failed with exit "
                       "status 137"]}, cfg(folder("rs_error"))),
        "complete_with_skipped_tasks": ({
            "running": False, "pipeline_status": "completed",
            "completed": True, "files_processed": 24, "processes_failed": 2,
            "failed_tasks": ["CHOPPER (barcode06_chunk3.fastq.gz)",
                             "CHOPPER (barcode09_chunk1.fastq.gz)"],
            "errors": []}, cfg(folder("rs_complete"))),
        "stopped_operator": ({
            "running": False, "pipeline_status": "stopped",
            "stopped_run": True, "stop_reason": "operator",
            "ended_at": "2026-11-27T09:30:12", "files_processed": 14,
            "errors": []}, cfg(folder("rs_stopped"))),
        "viewing_previous_run": (idle, cfg(previous_dir)),
    }
    out = {f"run_status.{name}": run_status_response(status, config)
           for name, (status, config) in cases.items()}
    running = cases["running_realtime"]
    for name, stalled in (("throughput_normal", False),
                          ("throughput_stalled", True)):
        out[f"run_status.{name}"] = run_status_response(
            *running, throughput=_throughput_view(stalled))
    # The controls: Start refused by readiness, and in visualization mode.
    not_ready = cfg(folder("rs_not_ready"))
    out["run_status.not_ready"] = run_status_response(
        idle, not_ready, readiness=_readiness_for(not_ready, RUN_CONTROL_FAILING))
    out["run_status.visualization_only"] = run_status_response(
        idle, dict(cfg(folder("rs_visualization")), visualization_only=True))
    out["run_status.offline_mode"] = run_status_response(
        idle, dict(cfg(folder("rs_offline")), offline_mode=True))
    return out


# --------------------------------------------------------------------------- #
# Samples
# --------------------------------------------------------------------------- #

#: Seconds before ``SAMPLES_SERVER_TIME`` of a sample's newest file, by
#: position, cycling: fresh, ageing, old, over an hour, and none.
_FRESHNESS_AGES = (5, 90, 600, 7300, None)


#: Alerts a sample raises on its own, in the sample selector.
_SELECTOR_ALERTS = {"barcode36": (1, "danger"), "barcode12": (2, "caution")}


def samples_response(infos) -> Dict[str, Any]:
    from nanometa_live.api.models import SamplesResponse, SampleView
    views = []
    for position, info in enumerate(infos):
        age = _FRESHNESS_AGES[position % len(_FRESHNESS_AGES)]
        alerts, tone = _SELECTOR_ALERTS.get(info.name, (0, "neutral"))
        views.append(SampleView(
            **dataclasses.asdict(info), alert_count=alerts, alert_tone=tone,
            last_data_at=None if age is None else SAMPLES_SERVER_TIME - age))
    return SamplesResponse(
        epoch=EPOCH, samples=views, server_time=SAMPLES_SERVER_TIME,
    ).model_dump(mode="json")


def _sample_infos(names: List[str], *, without_output=(), unreadable=None,
                  controls=()):
    from nanometa_live.core.utils.attribution import is_negative_control
    from nanometa_live.core.utils.sample_labels import display_sample_name
    from nanometa_live.viewmodels.samples import SampleInfo
    config = {"negative_control_samples": list(controls)}
    unreadable = unreadable or {}
    return [SampleInfo(
        name=n, display_name=display_sample_name(n),
        has_output=n not in without_output,
        negative_control=is_negative_control(n, config),
        unreadable_reports=unreadable.get(n, 0)) for n in names]


def sample_fixtures() -> Dict[str, dict]:
    ninety_six = [f"barcode{n:02d}" for n in range(1, 97)]
    return {
        "samples.two": samples_response(
            _sample_infos(["barcode01", "barcode02"])),
        "samples.ninety_six": samples_response(_sample_infos(
            ninety_six, without_output={"barcode07"},
            unreadable={"barcode13": 2}, controls=["barcode96"])),
    }


# --------------------------------------------------------------------------- #
# Readiness
# --------------------------------------------------------------------------- #

GIB = 1024 ** 3
MISSING = "/nonexistent"


def readiness_response(checks, *, error: Optional[str] = None,
                       checked: bool = True) -> Dict[str, Any]:
    from nanometa_live.api.models import ReadinessResponse
    from nanometa_live.app.utils.start_gate import readiness_blocks_start
    from nanometa_live.core.workflow.readiness_checker import ReadinessReport
    from nanometa_live.viewmodels.readiness import (
        ReadinessSnapshot, empty_readiness_state, not_checked_snapshot,
        serialize_report)
    if not checked:
        snapshot = not_checked_snapshot()
    else:
        state = (empty_readiness_state(error) if error
                 else serialize_report(ReadinessReport(checks=list(checks))))
        state["computed_at"] = READINESS_COMPUTED_AT
        snapshot = ReadinessSnapshot(state=state, ts=READINESS_COMPUTED_AT,
                                     fingerprint="fixture", checked=True)
    blocks = readiness_blocks_start(
        snapshot.state if snapshot.checked else None, {})
    return ReadinessResponse.from_snapshot(
        EPOCH, snapshot, blocks).model_dump(mode="json")


def readiness_fixtures(root: Path) -> Dict[str, dict]:
    from nanometa_live.core.utils.kraken_utils import KRAKEN_REQUIRED_FILES
    from nanometa_live.core.workflow.readiness_checker import (
        ReadinessChecker, _database_memory_verdict)
    from nanometa_live.viewmodels.readiness import NO_CONFIGURATION

    db = root / "kraken2_demo"
    db.mkdir()
    for name in KRAKEN_REQUIRED_FILES:
        (db / name).write_text("x")
    reads = root / "fastq_pass"
    reads.mkdir()
    (reads / "reads.fastq").write_text("x")
    out_dir = root / "results_demo"
    out_dir.mkdir()
    checker = ReadinessChecker()
    mode = {"sample_handling": "single_sample"}

    database_ok = checker._check_kraken_db({"kraken_db": str(db)})
    database_missing = checker._check_kraken_db(
        {"kraken_db": f"{MISSING}/kraken2_demo"})
    memory_ok = _database_memory_verdict(4 * GIB, 16 * GIB, True)
    memory_tight = _database_memory_verdict(11 * GIB, 16 * GIB, True)
    memory_short = _database_memory_verdict(20 * GIB, 16 * GIB, True)
    input_ok = checker._check_input_directory(
        {**mode, "nanopore_output_directory": str(reads)})
    input_missing = checker._check_input_directory(
        {**mode, "nanopore_output_directory": f"{MISSING}/fastq_pass"})
    output_ok = checker._check_output_directory(
        {"results_dir_override": str(out_dir)})
    output_missing = checker._check_output_directory(
        {"results_dir_override": f"{MISSING}/results_demo"})
    try:
        os.stat(f"{MISSING}/readiness_input")
    except OSError as exc:
        failure = str(exc)

    return {
        "readiness.not_checked": readiness_response([], checked=False),
        "readiness.ready": readiness_response(
            [database_ok, memory_ok, input_ok, output_ok]),
        "readiness.critical_failure": readiness_response(
            [database_missing, memory_short, input_ok, output_missing]),
        "readiness.warnings_only": readiness_response(
            [database_ok, memory_tight, input_missing, output_missing]),
        "readiness.check_error": readiness_response([], error=failure),
        "readiness.unconfigured": readiness_response(
            [], error=NO_CONFIGURATION),
    }


# --------------------------------------------------------------------------- #
# Organisms
# --------------------------------------------------------------------------- #

#: Viewed with the run's own read floor and validation switched on.
ORGANISMS_CONFIG: Dict[str, Any] = {"min_reads_for_validation": 10,
                                    "blast_validation": True}


def organisms_body(view) -> Dict[str, Any]:
    """The body of the route's response for ``view``, built by the route's
    own function."""
    from nanometa_live.api.organisms import organisms_response
    return organisms_response(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        view=view).model_dump(mode="json")


@contextlib.contextmanager
def _installed_watchlist(watched) -> Iterator[None]:
    """A loaded watchlist manager holding ``watched``, nothing written."""
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import (
        build_watchlist_manager, watchlist_entries)
    manager = build_watchlist_manager(watchlist_entries(watched))
    with patch.object(wm, "_watchlist_manager", manager), patch(
            "nanometa_live.core.taxonomy.taxid_mapping."
            "get_mapping_collection", lambda: None):
        yield


def _watch_set(tularensis: int = 900, anthracis: int = 180, coli: int = 22):
    """Nine entries: three with reads (as given) and six without."""
    from tests.organism_trees import WatchedTaxon
    return (
        WatchedTaxon(4004711, "Francisella tularensis", tularensis,
                     threat_level="critical", use_db_taxid=True),
        WatchedTaxon(4005020, "Bacillus anthracis", anthracis,
                     threat_level="critical", use_db_taxid=True),
        WatchedTaxon(4000549, "Escherichia coli", coli, ncbi_taxid=562,
                     threat_level="moderate"),
        WatchedTaxon(4003802, "Yersinia pestis", 0, threat_level="critical",
                     use_db_taxid=True),
        WatchedTaxon(4002115, "Brucella melitensis", 0, threat_level="high",
                     use_db_taxid=True),
        WatchedTaxon(4001702, "Burkholderia mallei", 0,
                     threat_level="critical", use_db_taxid=True),
        WatchedTaxon(4006310, "Coxiella burnetii", 0, threat_level="high",
                     use_db_taxid=True),
        WatchedTaxon(4007741, "Vibrio cholerae", 0, threat_level="high",
                     use_db_taxid=True),
        WatchedTaxon(4008266, "Clostridium botulinum", 0,
                     threat_level="critical", use_db_taxid=True),
    )


def _generated_frame(watched, *, seed: int, species: int = 120,
                     subspecies: int = 20):
    from tests.organism_trees import report_frame, report_rows
    return report_frame(report_rows(species, 20, 8, seed=seed,
                                    subspecies=subspecies, watched=watched))


def _shallow_frame(total: int):
    """A report of ``total`` reads with one species and no watched taxon."""
    import pandas as pd
    return pd.DataFrame(
        [(0.0, 0, 0, "U", 0, "unclassified"),
         (100.0, total, 0, "R", 1, "root"),
         (round(100.0 * (total - 2) / total, 2), total - 2, total - 2, "S",
          4100001, "  Genus species")],
        columns=["%", "cumul_reads", "reads", "rank", "taxid", "name"])


#: An organism on no watchlist that was validated on demand.
_CHECKED_TAXID = 1000049


#: One result per method and level, keyed by the detected entry's taxid, and
#: the one of ``_CHECKED_TAXID``.
def _validation_data() -> Dict[int, Dict[str, Any]]:
    return {
        4004711: {"status": "validated", "validation_rate": 92.4,
                  "validated_reads": 832, "total_reads": 900,
                  "minimap2_status": "no_data",
                  "minimap2_validated_reads": 0,
                  "minimap2_validation_rate": 0},
        4005020: {"status": "failed", "validation_rate": 12.0,
                  "validated_reads": 22, "total_reads": 180,
                  "minimap2_status": "failed",
                  "minimap2_validated_reads": 18,
                  "minimap2_validation_rate": 10.0,
                  "minimap2_avg_mapq": 17},
        4000549: {"status": "partial", "validation_rate": 64.0,
                  "validated_reads": 14, "total_reads": 22},
        _CHECKED_TAXID: {"status": "validated", "validation_rate": 88.9,
                         "validated_reads": 271, "total_reads": 305},
    }


def _checks():
    """The record of the check of ``_CHECKED_TAXID``, made at 14:20."""
    from nanometa_live.core.workflow.on_demand_helpers import CheckRecord
    when = ACK_NOW.replace(hour=14, minute=20)
    return {_CHECKED_TAXID: CheckRecord(when, "Genus0009 sp00049",
                                        _CHECKED_TAXID, "blast")}


def _many_views() -> Any:
    """400 kept rows, 129 watched entries of which 25 have reads."""
    from tests.organism_trees import scale_watchlist
    watched = tuple(dataclasses.replace(w, reads=w.reads if i < 25 else 0)
                    for i, w in enumerate(scale_watchlist(129)))
    from tests.organism_trees import report_frame, report_rows
    frame = report_frame(report_rows(3100, 400, 150, seed=2, subspecies=700,
                                     watched=watched))
    with _installed_watchlist(watched):
        return _build_view(frame, "All Samples")


def _build_view(frame, sample: str, *, config=None, **kwargs: Any):
    from nanometa_live.viewmodels.organisms import build_organisms_view
    return build_organisms_view(
        frame, sample=sample, config=config or ORGANISMS_CONFIG,
        watchlist=(), **kwargs)


def _state_views(root: Path) -> Dict[str, Any]:
    """The four views that carry no rows, each from the code that decides it."""
    import pandas as pd

    from nanometa_live.viewmodels import organisms
    gone = root / "organisms_results"
    gone.mkdir(exist_ok=True)

    def refuse(main_dir, sample):
        raise OSError("the report of barcode03 could not be read")

    with patch.object(organisms, "resolve_outdir_for_fingerprint",
                      lambda config: str(gone)), patch.object(
            organisms, "load_kraken_data", refuse), patch.object(
            organisms.logger, "disabled", True):
        failed = organisms.gather_organisms(
            config=ORGANISMS_CONFIG, sample="barcode03")
    return {
        "no_results": _build_view(None, "All Samples"),
        "no_output": _build_view(pd.DataFrame(), "barcode05",
                                 has_output=False),
        "not_measured": _build_view(pd.DataFrame(), "barcode05"),
        "error": failed,
    }


def _control_frame():
    from nanometa_live.core.utils.classification_loaders import (
        UnreadableReport, _with_issues)
    issue = UnreadableReport(
        path=f"{RESULTS_DIR}/kraken2/barcode16.kraken2.report.txt",
        sample="barcode16", reason=_empty_report_reason())
    return _with_issues(_generated_frame(_watch_set(0, 0, 6), seed=9),
                        [issue])


def organism_fixtures(root: Path) -> Dict[str, dict]:
    from tests.organism_trees import WatchedTaxon
    views: Dict[str, Any] = {}
    with _installed_watchlist(_watch_set()):
        views["all_samples"] = _build_view(
            _generated_frame(_watch_set(), seed=5), "All Samples")
        views["one_sample"] = _build_view(
            _generated_frame(_watch_set(310, 0, 7), seed=6), "barcode03")
        views["watched_detected_and_not"] = _build_view(
            _generated_frame(_watch_set(), seed=5), "All Samples",
            validation=_validation_data(), checks=_checks())
        views.update(_state_views(root))
    with _installed_watchlist(_watch_set(0, 0, 0)):
        views["shallow_with_caveat"] = _build_view(
            _shallow_frame(6), "barcode05")
        config = {**ORGANISMS_CONFIG, "negative_control_samples": ["barcode16"]}
        views["negative_control_and_unreadable"] = _build_view(
            _control_frame(), "barcode16", config=config)
    subspecies = _watch_set(300, 0, 0) + (WatchedTaxon(
        4004715, "Francisella tularensis subsp. holarctica", 40, rank="S1",
        threat_level="critical", use_db_taxid=True),)
    with _installed_watchlist(subspecies):
        views["subspecies"] = _build_view(
            _generated_frame(subspecies, seed=4, species=60, subspecies=30),
            "All Samples")
    views["many"] = _many_views()
    return {f"organisms.{name}": organisms_body(view)
            for name, view in views.items()}


# --------------------------------------------------------------------------- #
# Shared-rule case files
# --------------------------------------------------------------------------- #

#: Reads of the generated rows, per rank, in the order the view lists them
#: within a rank. Equal reads and reads that round to one abundance (the
#: abundance is two decimals of reads / 1000) are deliberate.
_RULE_READS = {
    "S": [5000, 3200, 1504, 1500, 1002, 1000, 1000, 640, 640, 300, 300, 300,
          120, 120, 50, 50, 25, 12, 12, 3],
    "S1": [1500, 900, 900, 640, 300, 120, 50, 12, 12, 3],
    "G": [6400, 3300, 1500, 1000, 1000, 640, 640, 640, 300, 200, 120, 100,
          50, 50, 25, 25, 12, 3],
    "F": [9000, 6400, 3300, 1000, 640, 300, 300, 120, 25, 3, 3, 3],
}
_RULE_BASE_TAXID = {"S": 1_000_000, "S1": 3_000_000, "G": 200_000,
                    "F": 100_000}
_RULE_TOTAL_READS = 1_000_000
#: The generated rows of these (rank, position) are watched entries.
_RULE_WATCHED = {("S", 0), ("S", 5), ("S1", 1), ("G", 2), ("F", 4)}


def _rule_rows() -> List[Dict[str, Any]]:
    """Rows in the API's row shape, in the order the view lists them: most
    reads first, equal reads in the order of S, S1, G, F."""
    from nanometa_live.api.models import OrganismRowView
    from nanometa_live.viewmodels.organisms import (
        OrganismRow, _abundance_text, read_support_level)
    rows = []
    for rank, reads in _RULE_READS.items():
        for i, n in enumerate(reads):
            pct = round(100.0 * n / (_RULE_TOTAL_READS / 100), 2)
            rows.append(OrganismRow(
                taxid=_RULE_BASE_TAXID[rank] + i, name=f"{rank} organism {i:02d}",
                rank=rank, reads=n, abundance=pct,
                abundance_text=_abundance_text(pct),
                read_support=read_support_level(n),
                watched=(rank, i) in _RULE_WATCHED))
    rows.sort(key=lambda r: -r.reads)
    return [OrganismRowView.from_row(r).model_dump(mode="json")
            for r in rows]


def _selection_cases(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from nanometa_live.viewmodels.organisms import (
        OrganismRow, select_organism_rows)
    typed = [OrganismRow(**r) for r in rows]
    rank_sets = [[], ["S"], ["S", "G"], ["S1", "F"],
                 ["S", "S1", "G", "F"]]
    cases = []
    for ranks in rank_sets:
        for low in (0, 0.1, 1.0, 1.5, 100.0):
            for top in (5, 6, 10, 100):
                chosen = select_organism_rows(typed, ranks, low, top)
                cases.append({"ranks": ranks, "min_abundance": low,
                              "top": top,
                              "taxids": [r.taxid for r in chosen]})
    # Every subset of three ranks: a top that cuts and one that does not.
    for ranks in itertools.combinations(("S", "S1", "G", "F"), 3):
        for low in (0, 1.0):
            for top in (5, 100):
                chosen = select_organism_rows(typed, list(ranks), low, top)
                cases.append({"ranks": list(ranks), "min_abundance": low,
                              "top": top,
                              "taxids": [r.taxid for r in chosen]})
    return cases


#: Raw filter values: what a URL can carry and what a caller can pass. Each
#: case changes one field of the baseline (ranks ["S"], min 1, top 20); the
#: strings "NaN" and "Infinity" are given to Python as the same strings.
#: ``_GRAMMAR_TEXTS`` are the edge inputs of the number grammar
#: (``normalise_organism_filters``): underscores, digits of other scripts,
#: space-like characters outside the six that are stripped, overflow, and
#: the notations the grammar reads or refuses. JSON writes the non-ASCII and
#: control characters as \u escapes, which load back as the same strings.
_GRAMMAR_TEXTS = [
    "2_0", "1_00", "2_5", "1_0", "1_0.5", "1e1_0",
    "\uff15", "\uff12\uff10", "\uff19", "\u0661\u0660", "\u0662\u0660",
    "\u096b", "\u0f20", "\U0001d7d3",
    "\ufeff10", "10\ufeff", "\x1c10", "10\x1c", "10\x1f", "\u00a010",
    "\u008510", "\u300010", "\u200b10",
    "  10\n", "\t10\t", "\v25\f", "\r30\r", " 20 ",
    "1e400", "-1e400", "1e-400",
    "0x10", "0b11", "1,5", "10 0", "inf", "1e", "e1", ".", "+", "--1",
    "+-1", "1d",
    "1.", ".5", "+.5", "-.5", "5.", "+7", "-0", "1E1", "1e2", "1e+1",
    "2.5e1", "00020",
]
_RAW_RANKS = [
    None, [], "", "S", "S1", "S,G", "S,F", ["G", "S"], ["S", "S", "G"],
    [" S1 ", "F"], [" s1 "], ["s", "G"], ["X", "Q"], ["F", "X"],
    [None, 5, "G"], ["S2", "S3"], ["F", "G", "S1", "S"],
    "S\ufeff", "\ufeffS", "\x1cS", "S\x1f", "\u00a0S", "S\x85", " G",
    " S1 ", "\tF\n", "\vS1\f", ["S", 1, None, "G"], ["\x1cS", "G"]]
_RAW_MIN = [
    None, "", "  ", 0, "0", 0.05, "0.05", " 2.5 ", -1, "-3", "abc", "NaN",
    "nan", "Infinity", "-Infinity", 100, 150, "1e3", True] + _GRAMMAR_TEXTS
_RAW_TOP = [
    None, "", 0, "0", 4, 5, "25", " 25 ", 100, 101, 100000, -3, 10.0, "10.0",
    "1e3", 10.5, "10.5", True, False, "abc", "NaN", "Infinity"] \
    + _GRAMMAR_TEXTS


def _normalise_cases() -> List[Dict[str, Any]]:
    from nanometa_live.viewmodels.organisms import normalise_organism_filters
    base = {"ranks": ["S"], "min": 1, "top": 20}
    cases = []
    for field, raws in (("ranks", _RAW_RANKS), ("min", _RAW_MIN),
                        ("top", _RAW_TOP)):
        for raw in raws:
            args = {**base, field: raw}
            ranks, low, top = normalise_organism_filters(
                args["ranks"], args["min"], args["top"])
            cases.append({**args, "result": {
                "ranks": list(ranks), "min_abundance": low, "top": top}})
    return cases


def organism_filter_rules() -> Dict[str, Any]:
    rows = _rule_rows()
    return {"rows": rows, "cases": _selection_cases(rows),
            "normalise": _normalise_cases()}


#: The words for the React page, which may not use green or red for
#: freshness: today's colour bands of the age pill, named without a colour.
_AGE_BANDS = {"success": "fresh", "warning": "ageing", "danger": "old",
              "secondary": "unknown"}
_AGES = [None, 0, 0.4, 1, 12, 59, 59.9, 60, 61, 119.9, 299.9, 300, 301,
         3599, 3599.9, 3600, 7200, -0.5, -1]


def age_label_rules() -> Dict[str, Any]:
    from nanometa_live.app.components.freshness_pill import (
        _band_for_age, _format_age_label)
    return {"cases": [
        {"age_s": age, "label": _format_age_label(age),
         "band": _AGE_BANDS[_band_for_age(age)[0]]} for age in _AGES]}


_DURATIONS = [None, 0, 0.4, 1, 59, 59.9, 60, 65, 192, 599.9, 600, 3599,
              3600, 3661, 3665, 86399, 86400, 360000, -1, -5.5, -3600]


def duration_label_rules() -> Dict[str, Any]:
    """Dash's three duration texts for each duration: the Run Time figure
    (``format_duration``, HH:MM:SS), the waiting banner's elapsed time
    (``waiting_elapsed_label``; null for an unknown duration, which the
    banner does not show) and the stalled throughput tile's age
    (``format_age_seconds``, "3m12s")."""
    from nanometa_live.app.utils.previous_run import format_duration
    from nanometa_live.app.utils.throughput import format_age_seconds
    from nanometa_live.viewmodels.dashboard import waiting_elapsed_label
    return {"cases": [
        {"seconds": s, "clock": format_duration(s),
         "elapsed": None if s is None else waiting_elapsed_label(s),
         "stall_age": format_age_seconds(s)}
        for s in _DURATIONS]}


#: URL texts of the Genome Coverage numbers: absent (None), the bounds, out of
#: range both ways, signs, ASCII and other whitespace, decimals, exponents,
#: nine and ten digits, other digit forms and separators.
_COVERAGE_NUMBER_TEXTS = [
    None, "", " ", "0", "1", "5", "10", "60", "61", "1000", "1001", "5000", "-1", "-5000",
    "+5", " 7 ", "\t12\n", "\x0b3\x0c", "\u00a05", "2.5", "5.0", "1e2", "abc", "0x10",
    "1_000", "000000005", "0000000005", "999999999", "1000000000", "\uff11\uff12",
    "\u0663", "--5", "+-5", "5 5",
]


def coverage_number_rules() -> Dict[str, Any]:
    """For each URL text of the confidence filter (min_mapq) and the depth
    threshold (depth): the integer the server applies
    (``normalise_coverage_query``: default for a text that is not one
    integer, nearest bound outside the range), which the form starts from,
    and whether the browser may apply the text before Apply
    (``coverage_number_accepted``). ``text`` null means the parameter is
    absent."""
    from nanometa_live.viewmodels.validation_coverage_detail import (
        coverage_number_accepted, normalise_coverage_query)
    cases = []
    for name, position in (("min_mapq", 0), ("depth", 1)):
        for text in _COVERAGE_NUMBER_TEXTS:
            raw = {} if text is None else {name: text}
            cases.append({"name": name, "text": text,
                          "applied": normalise_coverage_query(raw)[position],
                          "accepted": coverage_number_accepted(name, text)})
    return {"cases": cases}


#: Texts typed into a Configuration number field: the hand-typed texts of
#: plan 4b's Review Focus 4, signs, ASCII and other whitespace, decimals and
#: exponents in whole-number fields, nine and ten digits, digits of other
#: scripts, separators, notations and values that are not finite. Each
#: field's own bounds, and one past each, are added per field.
_CONFIG_NUMBER_TEXTS = [
    "1e3", " 30 ", "30.0", "-0", "9999999999", "abc", "", "\uff11\uff10",
    "0", "1", "5", "10", "+5", "-1", "\t12\n", "\x0b3\x0c", "\u00a05", "5\u00a0",
    "\u200b5", "2.5", ".5", "5.", "1e-2", "1E-2", "0.010", "-0.0", "1e400", "-1e400",
    "1e", "e1", ".", "+", "--1", "+-1", "0x10", "1_0", "1,5", "5 5", "inf", "NaN",
    "000000005", "0000000005", "999999999", "\u0663", "  ", "\x1c5",
]


def config_number_rules() -> Dict[str, Any]:
    """For each number field of the Configuration form and each text of
    ``_CONFIG_NUMBER_TEXTS`` plus the field's bounds: whether Apply takes
    the text, the value it reads, and the sentence a refusal reads
    (``number_accepted``). ``kind``, ``minimum``, ``minimum_exclusive`` and
    ``maximum`` are the field's grammar and bounds (``maximum`` the
    effective one, ``upper_bound``), which the page's view also carries, so
    the browser's check needs no table of its own."""
    from nanometa_live.viewmodels.configuration_fields import (
        FIELDS, NUMBER_KINDS, number_accepted, upper_bound)
    cases = []
    for spec in FIELDS:
        if spec.kind not in NUMBER_KINDS:
            continue
        high = upper_bound(spec)
        bounds = [spec.minimum, high, spec.minimum - 1, high + 1]
        if spec.kind == "decimal":
            bounds += [spec.minimum - 0.001, spec.minimum + 0.001, high + 0.001,
                       (spec.minimum + high) / 2]
        texts = list(_CONFIG_NUMBER_TEXTS)
        for bound in bounds:
            text = str(int(bound)) if float(bound).is_integer() else repr(float(bound))
            if text not in texts:
                texts.append(text)
        for text in texts:
            accepted, value, sentence = number_accepted(spec.key, text)
            cases.append({"key": spec.key, "kind": spec.kind,
                          "minimum": spec.minimum,
                          "minimum_exclusive": spec.minimum_exclusive,
                          "maximum": high,
                          "text": text, "accepted": accepted, "value": value,
                          "sentence": sentence})
    return {"cases": cases}


def rule_fixtures() -> Dict[str, dict]:
    return {"rules.organism_filter": organism_filter_rules(),
            "rules.age_label": age_label_rules(),
            "rules.duration_label": duration_label_rules(),
            "rules.coverage_numbers": coverage_number_rules(),
            "rules.config_numbers": config_number_rules()}


# --------------------------------------------------------------------------- #
# The Dashboard, the sample table, the general alerts, the pathogen report
# --------------------------------------------------------------------------- #

#: Times written into these fixtures: when the results were last seen to
#: change, and when a report or a list of notices was made.
DATA_CHANGED_AT = 1789999940.0
MADE_AT = 1790000000.0

SEQKIT_HEADER = (
    "file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\tmax_len"
    "\tQ1\tQ2\tQ3\tsum_gap\tN50\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\n")


def _flat_report(rows: List[Tuple[int, str, int]], unclassified: int) -> str:
    """A Kraken2 report: unclassified, root, then species (taxid, name, reads);
    without reads, the one-row placeholder nanometanf writes."""
    classified = sum(r for _t, _n, r in rows)
    total = classified + unclassified
    if total == 0:
        return "100.00\t0\t0\tU\t0\tunclassified\n"
    lines = [f"{100 * unclassified / total:6.2f}\t{unclassified}\t"
             f"{unclassified}\tU\t0\tunclassified",
             f"{100 * classified / total:6.2f}\t{classified}\t0\tR\t1\troot"]
    lines += [f"{100 * r / total:6.2f}\t{r}\t{r}\tS\t{t}\t    {n}"
              for t, n, r in rows]
    return "\n".join(lines) + "\n"


def _seqkit_text(sample: str, reads: int, bases: int, n50: int) -> str:
    avg = bases / reads
    return SEQKIT_HEADER + (
        f"{sample}.fastq.gz\tFASTQ\tDNA\t{reads}\t{bases}\t50\t{avg:.1f}"
        f"\t9000\t500\t{avg:.1f}\t1800\t0\t{n50}\t88.5\t70.0\t17.30\t44.0\n")


def _write_reports(results: Path, reports: Dict[str, Tuple[list, int]],
                   *, seqkit: bool = False) -> Path:
    """One flat report per sample ((rows, unclassified)), optionally a seqkit
    TSV each, every file left alone for longer than the stability window."""
    from tests.organism_trees import backdate
    kraken = results / "kraken2"
    kraken.mkdir(parents=True, exist_ok=True)
    for i, (sample, (rows, unclassified)) in enumerate(reports.items()):
        (kraken / f"{sample}.kraken2.report.txt").write_text(
            _flat_report(rows, unclassified))
        reads = sum(r for _t, _n, r in rows) + unclassified
        if seqkit and reads:
            target = results / "seqkit"
            target.mkdir(exist_ok=True)
            (target / f"{sample}.tsv").write_text(_seqkit_text(
                sample, reads, reads * (900 + 37 * i),
                (0, 640, 1500, 12345)[i % 4]))
    backdate(results)
    return results


def _clear_loader_state() -> None:
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    clear_all_loader_caches()
    invalidate_sample_cache()
    organisms_memo._memo.clear()
    dashboard_helpers._pathogen_check_memo.clear()


@contextlib.contextmanager
def _database(entries: List[Dict[str, Any]],
              profile: Optional[str]) -> Iterator[None]:
    """A loaded watchlist manager holding ``entries`` and a database whose
    profile is ``profile`` ("ncbi", "gtdb"; None: no profile loaded), with
    no taxid mapping; nothing written. The loaders' caches are cleared on
    entry and on exit."""
    from types import SimpleNamespace

    from nanometa_live.core.taxonomy.database_profile import (
        DatabaseProfile, Nomenclature)
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    profiles = {"ncbi": DatabaseProfile(taxids_are_ncbi=True,
                                        nomenclature=Nomenclature.NCBI),
                "gtdb": DatabaseProfile(taxids_are_ncbi=False,
                                        nomenclature=Nomenclature.GTDB)}
    collection = (None if profile is None
                  else SimpleNamespace(mappings={},
                                       profile=profiles[profile]))
    manager = build_watchlist_manager([dict(e, enabled=True)
                                       for e in entries])
    _clear_loader_state()
    try:
        with patch.object(wm, "_watchlist_manager", manager), patch(
                "nanometa_live.core.taxonomy.taxid_mapping."
                "get_mapping_collection", lambda: collection):
            yield
    finally:
        _clear_loader_state()


# The Dashboard's tiles ------------------------------------------------------

#: Three barcodes; barcode03 carries mostly unclassified reads.
_DASHBOARD_REPORTS = {
    "barcode01": ([(263, "Francisella tularensis", 900),
                   (562, "Escherichia coli", 3100),
                   (1280, "Staphylococcus aureus", 640)], 1200),
    "barcode02": ([(562, "Escherichia coli", 2400),
                   (1352, "Enterococcus faecium", 310)], 900),
    "barcode03": ([(562, "Escherichia coli", 120)], 2600),
}


def dashboard_body(view) -> Dict[str, Any]:
    from nanometa_live.api.models import DashboardResponse, DashboardViewModel
    return DashboardResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        view=DashboardViewModel.from_view(view)).model_dump(mode="json")


def _dashboard_view(main_dir: str, sample: Optional[str], *,
                    mean_q: Optional[float] = None, running: bool = False,
                    has_output: bool = True, qc_reads: int = 4800,
                    **patches: Any):
    """``gather_dashboard`` on the tree, its NanoPlot statistics given (a
    mean quality and a read count; without a mean quality, none found)."""
    from nanometa_live.viewmodels import dashboard
    nanoplot = ({"source": "nanoplot", "mean_read_quality": mean_q,
                 "number_of_reads": qc_reads} if mean_q is not None
                else {"source": "none"})
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(
            dashboard, "load_nanoplot_stats", lambda d: nanoplot))
        stack.enter_context(patch.object(dashboard, "get_qc_stats",
                                         lambda d: {}))
        stack.enter_context(patch.object(dashboard.logger, "disabled", True))
        for name, value in patches.items():
            stack.enter_context(patch.object(dashboard, name, value))
        return dashboard.gather_dashboard(
            config=CONFIG, sample=sample, main_dir=main_dir, running=running,
            run_started_at=None, has_output=has_output,
            data_changed_at=DATA_CHANGED_AT)


def dashboard_fixtures(root: Path) -> Dict[str, dict]:
    import pandas as pd

    from nanometa_live.viewmodels.dashboard import error_dashboard_view
    tree = str(_write_reports(root / "dashboard" / "results",
                              _DASHBOARD_REPORTS))
    empty = root / "dashboard_empty"
    empty.mkdir()

    def refuse(main_dir, sample):
        raise OSError("the report of barcode02 could not be read")

    views = {
        "all_samples": _dashboard_view(tree, None, mean_q=17.3),
        "one_sample": _dashboard_view(tree, "barcode01", mean_q=21.4),
        "quality_fair": _dashboard_view(tree, None, mean_q=12.0),
        "quality_poor": _dashboard_view(tree, None, mean_q=8.6),
        "quality_no_reads": _dashboard_view(tree, None, mean_q=0.0,
                                            qc_reads=0),
        "waiting_for_first_batch": _dashboard_view(str(empty), None,
                                                   running=True),
        "no_results": _dashboard_view("", None),
        "no_output": _dashboard_view(tree, "barcode05", has_output=False),
        "not_measured": _dashboard_view(
            tree, "barcode02", load_kraken_data=lambda d, s: pd.DataFrame()),
        "error": _dashboard_view(tree, "barcode02", mean_q=17.3,
                                 load_kraken_data=refuse),
        "response_failed": error_dashboard_view(
            None, "the view could not be serialised", DATA_CHANGED_AT),
    }
    return {f"dashboard.{name}": dashboard_body(view)
            for name, view in views.items()}


# The sample table -----------------------------------------------------------

def _alerts_by_sample():
    """Alerts of the table's fixtures: critical, watched only, one that
    reaches its threshold in no sample alone, and many."""
    from nanometa_live.viewmodels.alerts import SampleAlert
    tularensis = ("Francisella tularensis", "critical")
    return {
        "barcode01": (SampleAlert(*tularensis, 4429, True),
                      SampleAlert("Bacillus anthracis", "high", 120, True),
                      SampleAlert("Yersinia pestis", "critical", 4, False)),
        "barcode02": (SampleAlert("Escherichia coli", "watched", 2600, True),),
        "barcode16": (SampleAlert(*tularensis, 6, False),),
    }


def sample_table_body(rows, error: Optional[str] = None) -> Dict[str, Any]:
    from types import SimpleNamespace

    from nanometa_live.api.dashboard import _table_rows as with_alerts
    from nanometa_live.api.models import SampleTableResponse
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    snap = SimpleNamespace(
        samples=[], verdict=SimpleNamespace(state="ACTION_REQUIRED"),
        alerts=dataclasses.replace(EMPTY_ALERT_PANEL,
                                   by_sample=_alerts_by_sample()))
    return SampleTableResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR, error=error,
        rows=with_alerts(snap, rows, 10)
    ).model_dump(mode="json")


def _table_rows(main_dir: str, infos, *, failing: Tuple[str, ...] = ()):
    from nanometa_live.viewmodels import dashboard
    real = dashboard.sample_measures

    def measures(d, sample):
        if sample in failing:
            raise OSError(f"the QC statistics of {sample} could not be read")
        return real(d, sample)

    with patch.object(dashboard, "sample_measures", measures), \
            patch.object(dashboard.logger, "disabled", True):
        return dashboard.build_sample_table(config=CONFIG, main_dir=main_dir,
                                            samples=infos)


def _table_infos(names: List[str], *, without_output=(), controls=()):
    from nanometa_live.core.utils.sample_labels import display_sample_name
    from nanometa_live.viewmodels.samples import SampleInfo
    return [SampleInfo(name=n, display_name=display_sample_name(n),
                       has_output=n not in without_output,
                       negative_control=n in controls) for n in names]


def sample_table_fixtures(root: Path) -> Dict[str, dict]:
    """Every status and grade, a negative control, a sample without output
    and one whose measures could not be read; 96 barcodes; no results."""
    reports = {
        "barcode01": ([(562, "Escherichia coli", 4000)], 400),    # good
        "barcode02": ([(562, "Escherichia coli", 2600)], 1400),   # fair
        "barcode03": ([(562, "Escherichia coli", 800)], 2400),    # poor
        "barcode04": ([], 0),                                     # no reads
        "barcode05": ([(562, "Escherichia coli", 300)], 30),
        "barcode16": ([(263, "Francisella tularensis", 6)], 2200),
    }
    tree = str(_write_reports(root / "table" / "results", reports,
                              seqkit=True))
    names = list(reports) + ["barcode07"]                 # barcode07: no report
    six = _table_rows(tree, _table_infos(
        names, without_output=("barcode07",), controls=("barcode16",)),
        failing=("barcode05",))
    many = {f"barcode{n:02d}": ([(562, "Escherichia coli",
                                  400 + 37 * n)], 200 + 11 * n)
            for n in range(1, 97)}
    big = str(_write_reports(root / "table96" / "results", many,
                             seqkit=True))
    ninety_six = _table_rows(big, _table_infos(
        list(many), controls=("barcode96",)))
    return {
        "dashboard_samples.every_status": sample_table_body(six),
        "dashboard_samples.ninety_six": sample_table_body(ninety_six),
        "dashboard_samples.no_results": sample_table_body(()),
        "dashboard_samples.error": sample_table_body(
            (), error="the sample list could not be read"),
    }


# The general alerts ---------------------------------------------------------

#: Watched entries of the notices tree, two of them detected.
_NOTICE_ENTRIES = [
    {"taxid": 263, "name": "Francisella tularensis",
     "threat_level": "critical", "alert_threshold": 10},
    {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
     "alert_threshold": 10},
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "critical",
     "alert_threshold": 10},
]


def notices_body(notices) -> Dict[str, Any]:
    from nanometa_live.api.models import NoticesResponse
    return NoticesResponse.from_list(EPOCH, RESULTS_DIR,
                                     notices).model_dump(mode="json")


def _at_made_at(notices):
    """``notices`` with the computation time and every notice's time set to
    ``MADE_AT``: the engine stamps the wall clock."""
    from datetime import datetime

    from nanometa_live.core.utils.alert_engine import TIMESTAMP_FORMAT
    from nanometa_live.viewmodels import notices as nv
    text = datetime.fromtimestamp(MADE_AT).strftime(TIMESTAMP_FORMAT)
    fixed = tuple(dataclasses.replace(n, at=MADE_AT, at_text=text)
                  for n in notices.notices)
    return nv._notice_list(fixed, computed_at=(
        MADE_AT if notices.computed_at is not None else None))


def _notices(main_dir: str, status: Dict[str, Any], samples: List[str]):
    """``gather_notices`` with a fresh alert engine and a run-wide quality
    score of 50 (below the engine's target of 55)."""
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.core.utils import alert_engine
    from nanometa_live.viewmodels import notices as nv
    with patch.object(alert_engine, "_alert_engine",
                      alert_engine.AlertEngine()), patch.object(
            dashboard_helpers, "_estimate_quality_score",
            lambda *a, **k: 50), patch.object(nv.logger, "disabled", True), \
            patch.object(alert_engine.logger, "disabled", True):
        nv.clear_notices_memo()
        return _at_made_at(nv.gather_notices(
            config=CONFIG, main_dir=main_dir, status=status,
            available_samples=["All Samples"] + samples))


def notice_fixtures(root: Path) -> Dict[str, dict]:
    from nanometa_live.viewmodels.notices import EMPTY_NOTICES, error_notices
    samples = list(_DASHBOARD_REPORTS)
    tree = str(_write_reports(root / "notices" / "results",
                              _DASHBOARD_REPORTS))
    with _database(_NOTICE_ENTRIES, "ncbi"):
        complete = _notices(tree, {"running": False, "completed": True,
                                   "errors": ["CHOPPER (barcode02) failed"]},
                            samples)
        backlog = _notices(tree, {"running": True, "files_waiting": 260,
                                  "files_processed": 40}, samples)
    # 34 watched organisms above threshold: the pathogen group lists the
    # alert panel's 30 and states the other 4.
    levels = ("critical", "high", "moderate")
    many = [{"taxid": 4100000 + i, "db_taxid": 4100000 + i,
             "name": f"Watched organism {i:03d}",
             "threat_level": levels[i % 3], "alert_threshold": 10}
            for i in range(34)]
    capped_tree = str(_write_reports(
        root / "notices_capped" / "results",
        {"barcode01": ([(e["taxid"], e["name"], 40 + 7 * i)
                        for i, e in enumerate(many)], 1000)}))
    with _database(many, "ncbi"):
        capped = _notices(capped_tree, {"running": False, "completed": True},
                          ["barcode01"])
    return {
        "notices.run_complete": notices_body(complete),
        "notices.running_with_backlog": notices_body(backlog),
        "notices.pathogens_capped": notices_body(capped),
        "notices.none_computed": notices_body(EMPTY_NOTICES),
        "notices.computation_failed": notices_body(_at_made_at(
            error_notices(OSError("the QC statistics could not be read")))),
    }


# The pathogen report --------------------------------------------------------

#: An NCBI database: F. tularensis (validated in barcode01, 6 reads in the
#: declared negative control barcode04), B. anthracis below its threshold,
#: Y. pestis watched and absent, and an organism on no watchlist.
_REPORT_ENTRIES = [
    {"taxid": 263, "name": "Francisella tularensis",
     "threat_level": "critical", "alert_threshold": 10, "validated": True,
     "validation_date": "2026-08-19T10:00:00",
     "lineage": ["Bacteria", "Pseudomonadota", "Francisella"],
     "annotation": "Type B"},
    {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
     "alert_threshold": 1000,
     "gtdb_link": "https://gtdb.ecogenomic.org/tree?r=s__Bacillus_A%20anthracis"},
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "critical",
     "alert_threshold": 10},
]
_REPORT_REPORTS = {
    "barcode01": ([(263, "Francisella tularensis", 900),
                   (1392, "Bacillus anthracis", 40),
                   (1234567, "Testus commensalis", 300)], 1000),
    "barcode02": ([(263, "Francisella tularensis", 60),
                   (1234567, "Testus commensalis", 20)], 1000),
    "barcode03": ([(1392, "Bacillus anthracis", 12)], 1000),
    "barcode04": ([(263, "Francisella tularensis", 6)], 1000),
}
#: A GTDB database without a taxid mapping: B. anthracis on its grafted
#: node 4005020, beside a row that collides with its NCBI taxid 1392.
_GRAFTED_ENTRIES = [{"taxid": 1392, "name": "Bacillus anthracis",
                     "threat_level": "high", "alert_threshold": 10}]
_GRAFTED_REPORTS = {"barcode01": ([(4005020, "Bacillus_A anthracis", 600),
                                   (1392, "Gtdbus otherus", 40)], 1000)}
#: Three watched entries sharing NCBI taxid 562 on their own database nodes.
_FORK_ENTRIES = [
    {"taxid": 562, "db_taxid": db, "name": name, "threat_level": "high",
     "alert_threshold": 10}
    for name, db in (("Escherichia coli", 4000549),
                     ("Escherichia coli_E", 4000558),
                     ("Escherichia coli_F", 4000553))]
_FORK_REPORTS = {"barcode01": ([(4000549, "Escherichia coli", 100),
                                (4000553, "Escherichia coli_F", 11)], 1000)}


def report_body(report, opened_from: str, sample: Optional[str] = None,
                *, panel=None, log=None) -> Dict[str, Any]:
    """``panel``: the alert panel the report was read against; ``log``: the
    run's acknowledgements, an empty log without one."""
    from nanometa_live.api.models import (
        AckStateView, EntryRef, PathogenReportResponse, PathogenReportView)
    from nanometa_live.viewmodels.acknowledgements import (
        alert_reads_text, hit_of)
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    panel = panel or EMPTY_ALERT_PANEL
    hit = hit_of(panel, report.identity)
    return PathogenReportResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR, opened_from=opened_from,
        sample=sample or "All Samples",
        report=PathogenReportView.from_report(report),
        entry=EntryRef.from_identity(report.identity),
        acknowledgement=AckStateView.for_entry(
            panel, report.identity, log or ack_log(), ACK_NOW),
        alert_reads=hit.reads if hit else None,
        alert_reads_text=alert_reads_text(hit) if hit else None,
    ).model_dump(mode="json")


class _Opener:
    """Reports of one tree, opened as the three routes open them: the alert
    panel as the hub computes it (the verdict, then the panel from its
    hits), the Organisms view's watched cards for their entry keys."""

    def __init__(self, main_dir: Path):
        from nanometa_live.core.utils.sample_detector import (
            get_available_samples)
        from nanometa_live.viewmodels.alerts import gather_alert_panel
        from nanometa_live.viewmodels.verdict import gather_verdict
        self.main_dir = str(main_dir)
        self.config = {**CONFIG, "results_output_directory": self.main_dir,
                       "negative_control_samples": ["barcode04"]}
        samples = get_available_samples(self.main_dir)
        result = gather_verdict(
            config=self.config, status={"running": False, "completed": True},
            dir_seen=True, validation_has_results=True,
            available_samples=samples, load_error_log_level=logging.DEBUG)
        self.panel = gather_alert_panel(result, self.config, samples,
                                        error_log_level=logging.DEBUG)

    def entry_key(self, name: str, sample: Optional[str] = None) -> int:
        from nanometa_live.viewmodels.organisms import gather_organisms
        view = gather_organisms(config=self.config, sample=sample,
                                main_dir=self.main_dir)
        return next(w.entry_key for w in view.watched if w.name == name)

    def card_opening(self, name: str) -> int:
        """The number the React alert card opens its report by: the card's
        report taxid, else its taxid (fork entries share the taxid)."""
        card = next(c for c in self.panel.cards if c.name == name)
        return card.attribution_taxid or card.taxid

    def body(self, key: int, opened_from: str, sample: Optional[str] = None,
             log=None) -> Dict[str, Any]:
        from nanometa_live.viewmodels import pathogen_report
        with patch.object(pathogen_report.time, "time", lambda: MADE_AT):
            report = pathogen_report.gather_pathogen_report(
                config=self.config, main_dir=self.main_dir, taxid=key,
                sample=sample, snapshot_alerts=self.panel,
                opened_from=opened_from)
        assert report is not None, (key, opened_from)
        return report_body(report, opened_from, sample, panel=self.panel,
                           log=log)


def _ncbi_reports(root: Path) -> Dict[str, dict]:
    results = _write_reports(root / "report_ncbi" / "results",
                             _REPORT_REPORTS)
    _write_validation(results, {"barcode01": {263: "Francisella tularensis"}})
    from tests.organism_trees import backdate
    backdate(results)
    with _database(_REPORT_ENTRIES, "ncbi"):
        o = _Opener(results)
        tularensis = o.card_opening("Francisella tularensis")
        return {
            "alert_with_negative_control": o.body(tularensis, "alert"),
            "alert_one_sample": o.body(tularensis, "alert", "barcode02"),
            "alert_acknowledged": o.body(tularensis, "alert", log=ack_log(
                *((h, h.reads) for h in o.panel.action_hits))),
            "below_threshold_watched": o.body(
                o.entry_key("Bacillus anthracis"), "watched"),
            "watched_not_detected": o.body(
                o.entry_key("Yersinia pestis"), "watched"),
            "not_watched": o.body(1234567, "organism"),
        }


def _gtdb_reports(root: Path) -> Dict[str, dict]:
    results = _write_reports(root / "report_gtdb" / "results",
                             _GRAFTED_REPORTS)
    with _database(_GRAFTED_ENTRIES, "gtdb"):
        o = _Opener(results)
        out = {
            "grafted_from_alert": o.body(
                o.card_opening("Bacillus anthracis"), "alert"),
            "grafted_from_watched": o.body(
                o.entry_key("Bacillus anthracis"), "watched"),
            "grafted_from_row": o.body(4005020, "organism"),
            "colliding_row_not_watched": o.body(1392, "organism"),
        }
    results = _write_reports(root / "report_forks" / "results",
                             _FORK_REPORTS)
    with _database(_FORK_ENTRIES, "gtdb"):
        o = _Opener(results)
        for name, label in (("Escherichia coli", "fork_e_coli"),
                            ("Escherichia coli_E", "fork_e_coli_e"),
                            ("Escherichia coli_F", "fork_e_coli_f")):
            out[label] = o.body(o.entry_key(name), "watched")
        # The same entries from their alert cards (E. coli_E has no reads
        # and no card).
        for name, label in (("Escherichia coli", "fork_e_coli_from_alert"),
                            ("Escherichia coli_F",
                             "fork_e_coli_f_from_alert")):
            out[label] = o.body(o.card_opening(name), "alert")
    return out


def pathogen_report_fixtures(root: Path) -> Dict[str, dict]:
    from nanometa_live.viewmodels import pathogen_report
    out = {**_ncbi_reports(root), **_gtdb_reports(root)}
    with patch.object(pathogen_report.time, "time", lambda: MADE_AT):
        failed = pathogen_report.error_report(
            263, "the report of barcode01 could not be read")
        failed_watched = pathogen_report.error_report(
            None, "the report of barcode01 could not be read",
            entry_key=4000553)
    out["error"] = report_body(failed, "alert")
    out["error_from_watched"] = report_body(failed_watched, "watched")
    return {f"pathogen_report.{name}": body for name, body in out.items()}


# The Reports page ------------------------------------------------------------

def reports_body(view=None, error: Optional[str] = None) -> Dict[str, Any]:
    from nanometa_live.api.models import ReportsResponse, ReportsViewModel
    return ReportsResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        view=ReportsViewModel.from_view(view) if view is not None else None,
        error=error).model_dump(mode="json")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _batch_reports_tree(results: Path) -> Path:
    """The MultiQC report, the execution report and a trace; no live
    statistics (a batch run)."""
    (results / "multiqc").mkdir(parents=True)
    (results / "multiqc" / "multiqc_report.html").write_text("<html></html>")
    info = results / "pipeline_info"
    info.mkdir()
    (info / "execution_report_2026-11-29.html").write_text("<html></html>")
    (info / "execution_trace_2026-11-29.txt").write_text("task_id\n")
    return results


def _realtime_reports_tree(results: Path) -> Path:
    """A real-time run: live statistics with alerts, two taxpasta profiles,
    one assembly produced and one target declined; no pipeline report yet."""
    _write_json(results / "realtime_stats" / "cumulative_stats.json", {
        "session_info": {"total_batches": 3},
        "totals": {"total_estimated_reads": 596019},
        "performance": {"reads_per_second": 168.25, "files_per_second": 0.4,
                        "batches_per_minute": 2.5},
        "trends": {"batch_read_counts": [120, 340, 290]}})
    _write_json(results / "realtime_stats" / "alerts.json", {"alerts": [
        {"level": "warning", "message": "Throughput dropped below 50 reads/s"},
        {"level": "error", "message": "No new files for 10 minutes"}]})
    tp = results / "taxpasta"
    tp.mkdir(parents=True)
    (tp / "barcode01.tsv").write_text("taxonomy_id\tcount\n263\t3554\n")
    (tp / "barcode02.tsv").write_text("taxonomy_id\tcount\n263\t12\n")
    _write_reports(results, {"barcode01": (
        [(263, "Francisella tularensis", 3554)], 100)})
    asm = results / "canonical" / "assembly"
    _write_json(asm / "barcode01.assembly_stats.json", {
        "sample_id": "barcode01",
        "summary": {"total_contigs": 2, "total_length": 41000,
                    "largest_contig": 38949, "n50": 38949,
                    "circular_contigs": 1},
        "contigs": [{"name": "contig_1", "length": 38949, "coverage": 41.0,
                     "is_circular": True},
                    {"name": "contig_2", "length": 2051, "coverage": 6.0,
                     "is_circular": False}]})
    _write_json(asm / "barcode02.taxid263.assembly_decision.json", {
        "sample_id": "barcode02", "taxid": 263, "decision": "declined",
        "reason": "insufficient_depth", "low_depth_override": False,
        "reason_text": "Estimated depth 0.4x is below the 30x required.",
        "estimated_depth": 0.4, "required_depth": 30.0})
    return results


def _decision_record(results: Path, sample: str, taxid: Optional[int],
                     **record: Any) -> None:
    name = sample + (f".taxid{taxid}" if taxid else "")
    _write_json(results / "canonical" / "assembly"
                / f"{name}.assembly_decision.json",
                {"sample_id": sample, "taxid": taxid, **record})


def _assembly_failed_tree(results: Path) -> Path:
    """An isolated assembly task (lost-input marker) beside one decline."""
    _write_json(results / "pipeline_info" / "lost_inputs"
                / "FLYE.barcode03.abc.json",
                {"stage": "FLYE", "sample": "barcode03", "exit_status": 1,
                 "input_files": ["/w/barcode03.fastq.gz"]})
    _decision_record(results, "barcode02", 263, decision="declined",
                     reason="insufficient_depth", low_depth_override=False,
                     reason_text="Estimated depth 0.4x is below the 30x required.",
                     estimated_depth=0.4, required_depth=30.0)
    return results


def _assembly_failed_beside_tree(results: Path) -> Path:
    """A produced assembly beside an isolated assembly task of another sample."""
    _write_json(results / "canonical" / "assembly"
                / "barcode01.assembly_stats.json", {
        "sample_id": "barcode01",
        "summary": {"total_contigs": 1, "total_length": 38949,
                    "largest_contig": 38949, "n50": 38949,
                    "circular_contigs": 1},
        "contigs": [{"name": "contig_1", "length": 38949, "coverage": 41.0,
                     "is_circular": True}]})
    _write_json(results / "pipeline_info" / "lost_inputs"
                / "FLYE.barcode03.abc.json",
                {"stage": "FLYE", "sample": "barcode03", "exit_status": 1,
                 "input_files": ["/w/barcode03.fastq.gz"]})
    return results


def _assembly_declined_tree(results: Path) -> Path:
    """Two declines: one with its depth and shortfall, one without reads."""
    _decision_record(results, "barcode06", 263, decision="declined",
                     reason="insufficient_depth", low_depth_override=False,
                     reason_text="Estimated depth 1.9x is below the 30x required.",
                     estimated_depth=1.9, required_depth=30.0,
                     shortfall_bases=56000000)
    _decision_record(results, "barcode07", None, decision="declined",
                     reason="no_reads", low_depth_override=False,
                     reason_text="No reads were assigned to this target.")
    return results


def _assembly_fragments_tree(results: Path) -> Path:
    """A produced assembly below 10x made with the low-depth override, and a
    decision record outside the closed vocabulary."""
    _write_json(results / "canonical" / "assembly"
                / "barcode05.taxid263.assembly_stats.json", {
        "sample_id": "barcode05", "taxid": 263,
        "summary": {"total_contigs": 63, "total_length": 570013,
                    "largest_contig": 38949, "n50": 12368,
                    "circular_contigs": 0},
        "contigs": [{"name": "contig_1", "length": 38949, "coverage": 4.0,
                     "is_circular": False}]})
    _decision_record(results, "barcode05", 263, decision="attempt",
                     reason="low_depth_override", low_depth_override=True,
                     reason_text="Assembling taxid 263 in barcode05 at 0.21x: "
                                 "the contigs will be fragments.")
    _decision_record(results, "barcode09", None, decision="queued",
                     reason="later", reason_text="Text the pipeline wrote.")
    return results


def _realtime_window_tree(results: Path) -> Path:
    """Live statistics whose trend has gaps, covers the last batches of the
    session only, and whose alerts pass the page's cap."""
    trend: List[Any] = [100 + i for i in range(100)]
    trend[10] = "n/a"
    trend[11] = None
    _write_json(results / "realtime_stats" / "cumulative_stats.json", {
        "session_info": {"total_batches": 250},
        "totals": {"total_estimated_reads": 25000},
        "performance": {"reads_per_second": 12.0, "files_per_second": 0.1,
                        "batches_per_minute": 0.5},
        "trends": {"batch_read_counts": trend}})
    alerts: List[Any] = [{"level": "info", "message": f"Batch {i} arrived"}
                         for i in range(27)]
    alerts.append("not an alert")
    _write_json(results / "realtime_stats" / "alerts.json", {"alerts": alerts})
    return results


def _fixed_stamps(view):
    """``view`` with a fixed ``content_stamp`` per produced report: the real
    one names the file's mtime, size and inode, which differ per build."""
    return dataclasses.replace(view, pipeline_reports=tuple(
        dataclasses.replace(r, content_stamp=f"{r.key}-stamp")
        if r.content_stamp is not None else r
        for r in view.pipeline_reports))


def reports_fixtures(root: Path) -> Dict[str, dict]:
    from nanometa_live.viewmodels.reports import gather_reports
    batch = _batch_reports_tree(root / "reports_batch" / "results")
    live = _realtime_reports_tree(root / "reports_live" / "results")
    enabled = {"enable_assembly": True}

    def tree(name: str) -> str:
        path = root / f"reports_{name}" / "results"
        path.mkdir(parents=True)
        return str(path)

    views = {
        "batch_run": gather_reports(config={"enable_assembly": False},
                                    main_dir=str(batch)),
        "realtime_run": gather_reports(config=enabled, main_dir=str(live)),
        "no_results": gather_reports(config=CONFIG, main_dir=""),
        "assembly_awaiting": gather_reports(config=enabled,
                                            main_dir=tree("awaiting")),
        "assembly_unknown": gather_reports(config={}, main_dir=tree("unknown")),
        "assembly_failed": gather_reports(
            config=enabled, main_dir=str(_assembly_failed_tree(
                Path(tree("failed"))))),
        "assembly_failed_beside": gather_reports(
            config=enabled, main_dir=str(_assembly_failed_beside_tree(
                Path(tree("failed_beside"))))),
        "assembly_declined": gather_reports(
            config=enabled, main_dir=str(_assembly_declined_tree(
                Path(tree("declined"))))),
        "assembly_fragments": gather_reports(
            config=enabled, main_dir=str(_assembly_fragments_tree(
                Path(tree("fragments"))))),
        "realtime_window": gather_reports(
            config={"enable_assembly": False}, main_dir=str(
                _realtime_window_tree(Path(tree("window"))))),
    }
    out = {name: reports_body(_fixed_stamps(view))
           for name, view in views.items()}
    out["response_failed"] = reports_body(
        error="the realtime statistics could not be read")
    return {f"reports.{name}": body for name, body in out.items()}


# The Quality Control page -----------------------------------------------------

#: The time every file of a QC tree is dated at; each sample's own files
#: are a minute apart after it (``_qc_tree``), so a chart over time has a
#: point per minute.
QC_FILE_TIME = 1789990000.0


def qc_body(view) -> Dict[str, Any]:
    from nanometa_live.api.models import QcResponse
    return QcResponse.from_view(EPOCH, RESULTS_DIR, view).model_dump(
        mode="json")


def qc_table_body(table) -> Dict[str, Any]:
    from nanometa_live.api.models import QcTableResponse
    return QcTableResponse.from_view(EPOCH, RESULTS_DIR, table).model_dump(
        mode="json")


def qc_charts_body(charts) -> Dict[str, Any]:
    from nanometa_live.api.models import QcChartsResponse
    return QcChartsResponse.from_view(EPOCH, RESULTS_DIR, charts).model_dump(
        mode="json")


def _qc_dated(results: str) -> str:
    """Date the tree at ``QC_FILE_TIME`` and each sample's own files (named
    after it) a minute apart after it, in name order."""
    from tests.qc_trees import backdate
    backdate(results, QC_FILE_TIME)
    names: List[str] = []
    for dirpath, _dirs, files in os.walk(results):
        names += [f.split(".")[0] for f in files
                  if f.startswith("barcode")]
    order = {n: i for i, n in enumerate(sorted(set(names)))}
    for dirpath, _dirs, files in os.walk(results):
        for f in files:
            stem = f.split(".")[0]
            if stem in order:
                at = QC_FILE_TIME + 60 * (order[stem] + 1)
                os.utime(os.path.join(dirpath, f), (at, at))
    return results


def _qc_tree(root: Path, name: str, group: str = "qc") -> str:
    from tests.qc_trees import build_tree
    return _qc_dated(build_tree(root / f"{group}_{name}" / "results", name,
                                QC_FILE_TIME))


def _qc_view(main_dir: str, sample: Optional[str], *, config=None,
             inbox_files: Optional[int] = None, has_output: bool = True,
             **patches: Any):
    """``gather_qc`` on the tree, the loaders of ``qc_inputs`` patched by
    name where given."""
    from nanometa_live.viewmodels import qc, qc_inputs
    _clear_loader_state()
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(qc.logger, "disabled", True))
        for name, value in patches.items():
            stack.enter_context(patch.object(qc_inputs, name, value))
        return qc.gather_qc(config=config or CONFIG, main_dir=main_dir,
                            sample=sample, has_output=has_output,
                            data_changed_at=DATA_CHANGED_AT,
                            inbox_files=inbox_files)


def qc_fixtures(root: Path) -> Dict[str, dict]:
    """The page of all samples on a chopper run with an inbox count, of one
    sample per QC tool, in amplicon mode, with a read-set mismatch, and in
    each state that states nothing."""
    import pandas as pd

    from nanometa_live.api.qc import SERIALISE_FAILED
    from nanometa_live.viewmodels.qc import error_qc_view
    fastp = _qc_tree(root, "fastp")
    chopper = _qc_tree(root, "chopper")
    kraken = _qc_tree(root, "kraken_only")

    def refuse(main_dir, sample):
        raise OSError("the report of barcode02 could not be read")

    views = {
        "all_samples": _qc_view(chopper, None, inbox_files=12),
        "fastp": _qc_view(fastp, "barcode01"),
        "chopper": _qc_view(chopper, "barcode02"),
        "seqkit_only": _qc_view(_qc_tree(root, "seqkit_only"), "barcode01"),
        "amplicon": _qc_view(_qc_tree(root, "amplicon"), None,
                             config=dict(CONFIG, chopper_minlength=200)),
        "read_set_mismatch": _qc_view(chopper, "barcode01"),
        "not_measured": _qc_view(kraken, "barcode01",
                                 load_kraken_data=lambda d, s: pd.DataFrame()),
        "no_output": _qc_view(kraken, "barcode03", has_output=False),
        "error": _qc_view(kraken, "barcode02", load_kraken_data=refuse),
        "no_results": _qc_view("", None),
        # What the routes answer for a view the model refuses.
        "response_failed": error_qc_view(None, SERIALISE_FAILED),
    }
    return {f"qc.{name}": qc_body(view) for name, view in views.items()}


def qc_samples_fixtures(root: Path) -> Dict[str, dict]:
    """Every status with a declared negative control, 96 barcodes, and each
    state without rows."""
    from nanometa_live.viewmodels import qc_table
    from tests.qc_trees import tree_96
    every = _qc_tree(root, "every_status")
    big = _qc_dated(tree_96(root / "qc96" / "results", at=QC_FILE_TIME))
    empty = root / "qc_samples_empty" / "results"
    empty.mkdir(parents=True)

    def refuse(main_dir):
        raise OSError("the QC statistics of barcode02 could not be read")

    def table(main_dir: str, controls=(), **patches: Any):
        _clear_loader_state()
        config = dict(CONFIG, negative_control_samples=list(controls))
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(qc_table.logger, "disabled",
                                             True))
            for name, value in patches.items():
                stack.enter_context(patch.object(qc_table, name, value))
            return qc_table.gather_qc_table(config=config, main_dir=main_dir)

    tables = {
        "every_status": table(every, ("barcode04",)),
        "ninety_six": table(big, ("barcode96",)),
        "empty": table(str(empty)),
        "no_results": table(""),
        "error": table(every, sample_statistics_records=refuse),
    }
    return {f"qc_samples.{name}": qc_table_body(t)
            for name, t in tables.items()}


def qc_charts_fixtures(root: Path) -> Dict[str, dict]:
    """The charts of each source, and each state without series."""
    from nanometa_live.viewmodels import qc_charts
    empty = root / "qc_charts_empty" / "results"
    empty.mkdir(parents=True)

    def refuse(main_dir):
        raise OSError("the fastp report of barcode02 could not be read")

    def charts(main_dir: str, **patches: Any):
        _clear_loader_state()
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(qc_charts.logger, "disabled",
                                             True))
            for name, value in patches.items():
                stack.enter_context(patch.object(qc_charts, name, value))
            return qc_charts.gather_qc_charts(config=CONFIG,
                                              main_dir=main_dir)

    fastp = _qc_tree(root, "fastp", "qc_charts")
    out = {
        "fastp": charts(fastp),
        "seqkit": charts(_qc_tree(root, "seqkit_only", "qc_charts")),
        "kraken2_only": charts(_qc_tree(root, "kraken_only", "qc_charts")),
        "empty": charts(str(empty)),
        "no_results": charts(""),
        "error": charts(fastp, load_fastp_per_sample=refuse),
    }
    return {f"qc_charts.{name}": qc_charts_body(c) for name, c in out.items()}


# The Taxonomy page ------------------------------------------------------------

#: Database flags of the two trees: an NCBI-shaped one, and a flextaxd/GTDB
#: build whose backbone keeps NCBI taxids and whose grafted names need the
#: GTDB genus variants.
_NCBI_FLAGS = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}
_GTDB_FLAGS = {"taxids_are_ncbi": True, "generates_gtdb_variants": True}


def taxonomy_body(view) -> Dict[str, Any]:
    from nanometa_live.api.models import TaxonomyResponse
    return TaxonomyResponse.from_view(EPOCH, RESULTS_DIR, view).model_dump(
        mode="json")


def _taxonomy_view(main_dir: str, sample: Optional[str],
                   entries: List[Dict[str, Any]], *, n_samples: int = 1,
                   has_output: bool = True, flags=None,
                   raw: Optional[Dict[str, str]] = None, **patches: Any):
    """``gather_taxonomy`` on the tree with ``entries`` watched and the
    settings ``raw`` applied; names of the view module patched where given."""
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from nanometa_live.viewmodels import taxonomy as tx
    from tests.organism_trees import build_watchlist_manager
    from tests.taxonomy_trees import config_for
    _clear_loader_state()
    config = dict(CONFIG, **config_for(main_dir)) if main_dir else CONFIG
    settings = tx.normalise_taxonomy_settings(
        raw or {}, config=config, n_samples=n_samples,
        aggregate=sample is None)
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(tx.logger, "disabled", True))
        stack.enter_context(patch.object(
            wm, "_watchlist_manager", build_watchlist_manager(entries)))
        stack.enter_context(patch(
            "nanometa_live.core.taxonomy.taxid_mapping."
            "get_mapping_collection", lambda: None))
        for name, value in patches.items():
            stack.enter_context(patch.object(tx, name, value))
        return tx.gather_taxonomy(
            config=config, sample=sample, main_dir=main_dir,
            settings=settings, has_output=has_output,
            profile=flags or _NCBI_FLAGS, n_samples=n_samples)


def taxonomy_fixtures(root: Path) -> Dict[str, dict]:
    """The Sankey and the Sunburst of one barcode, a grafted watched
    organism on a GTDB-shaped database, rank colours, filters that leave
    nothing, a report with no classified read, an unreadable report beside
    a readable one, and each state that draws nothing."""
    from nanometa_live.api.taxonomy import SERIALISE_FAILED, _error_view
    from nanometa_live.viewmodels import taxonomy as tx
    from tests import taxonomy_trees as tt

    def tree(name: str, writer) -> Tuple[str, List[Dict[str, Any]]]:
        results = str(root / f"taxonomy_{name}" / "results")
        return results, writer(results)

    small, watched = tree("small", tt.small_tree)
    gtdb, gtdb_watched = tree("gtdb", tt.gtdb_tree)
    unreadable, _none = tree("unreadable", tt.unreadable_tree)
    unclassified, _none = tree("unclassified", tt.unclassified_tree)

    def refuse(main_dir, sample):
        raise OSError("the report of barcode01 could not be read")

    views = {
        "sankey": _taxonomy_view(small, "barcode01", watched),
        "sunburst": _taxonomy_view(small, "barcode01", watched,
                                   raw={"view": "sunburst"}),
        "watched": _taxonomy_view(gtdb, "barcode01", gtdb_watched,
                                  flags=_GTDB_FLAGS),
        "rank_colours": _taxonomy_view(
            small, "barcode01", watched,
            raw={"color": "tableau", "preset": "full", "max_taxa": "5"}),
        # Unwatched: a watched taxon is exempt from the minimum.
        "filtered_to_nothing": _taxonomy_view(
            small, "barcode01", [], raw={"min_reads": "999999"}),
        "unclassified": _taxonomy_view(unclassified, "barcode01", []),
        "unreadable_report": _taxonomy_view(unreadable, None, [],
                                            n_samples=2),
        "not_measured": _taxonomy_view(unreadable, "barcode02", [],
                                       n_samples=2),
        "no_output": _taxonomy_view(small, "barcode02", watched,
                                    n_samples=2, has_output=False),
        "error": _taxonomy_view(small, "barcode01", watched,
                                load_kraken_data=refuse),
        "no_results": _taxonomy_view("", None, []),
    }
    settings = views["sunburst"].settings
    views["response_failed"] = _error_view(
        "barcode01", settings, views["sunburst"].min_reads_hint,
        SERIALISE_FAILED)
    assert views["error"].state == tx.STATE_ERROR
    return {f"taxonomy.{name}": taxonomy_body(view)
            for name, view in views.items()}


# The Validation page ----------------------------------------------------------

#: One watched organism, so that a diagnosis without results is not "nothing
#: to validate".
_VALIDATION_ENTRIES = [{"name": "Staphylococcus aureus", "taxid": 1280,
                        "threat_level": "medium", "enabled": True}]


def validation_body(view) -> Dict[str, Any]:
    from nanometa_live.api.models import ValidationResponse
    return ValidationResponse.from_view(EPOCH, RESULTS_DIR, view).model_dump(
        mode="json")


def validation_reads_body(view) -> Dict[str, Any]:
    from nanometa_live.api.models import ValidationReadsResponse
    return ValidationReadsResponse.from_view(
        EPOCH, RESULTS_DIR, view).model_dump(mode="json")


class _ReferenceDatabases:
    """The genome manager's answer about reference databases, without a
    genome cache: ``missing`` taxids have a genome but no BLAST database."""

    def __init__(self, missing: Tuple[int, ...] = ()):
        self.missing = missing

    def blast_db_status(self, taxids):
        return {"present": [t for t in taxids if t not in self.missing],
                "missing": [t for t in taxids if t in self.missing],
                "no_genome": []}


@contextlib.contextmanager
def _validation_context(entries, databases=None) -> Iterator[None]:
    """``entries`` watched, no taxid mappings, the view modules' warnings
    silenced; with ``databases``, the watched taxids and the genome
    manager's database answer of a diagnosis."""
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    from tests.organism_trees import build_watchlist_manager
    _clear_loader_state()
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.object(vv.logger, "disabled", True))
        stack.enter_context(patch.object(vr.logger, "disabled", True))
        for name in ("blast_validation_parser", "blast_stats"):
            stack.enter_context(patch.object(logging.getLogger(
                f"nanometa_live.core.parsers.{name}"), "disabled", True))
        stack.enter_context(patch.object(
            wm, "_watchlist_manager", build_watchlist_manager(entries)))
        stack.enter_context(patch(
            "nanometa_live.core.taxonomy.taxid_mapping."
            "get_mapping_collection", lambda: None))
        if databases is not None:
            stack.enter_context(patch(
                "nanometa_live.core.config.parameter_mapping."
                "get_validation_species",
                lambda config: ([str(e["taxid"]) for e in entries], [])))
            stack.enter_context(patch(
                "nanometa_live.core.utils.genome_manager.get_genome_manager",
                lambda **kwargs: databases))
        yield


def _validation_view(main_dir: str, sample: Optional[str], *, entries=(),
                     databases=None, running: bool = False,
                     view_mode: str = "cumulative", batch=None, **config: Any):
    """``gather_validation`` on the tree (``main_dir`` "" for none)."""
    from nanometa_live.viewmodels import validation as vv
    from tests.validation_trees import config_for
    with _validation_context(list(entries), databases):
        return vv.gather_validation(
            config=config_for(main_dir or "/nonexistent", **config),
            backend_status={"running": running}, sample=sample,
            main_dir=main_dir, view_mode=view_mode, batch=batch,
            profile=_NCBI_FLAGS)


def _validation_reads(main_dir: str, sample: str, taxid: int):
    """``gather_reads`` of the BLAST result of (``sample``, ``taxid``) in
    the cumulative view, as the per-read route builds it."""
    from nanometa_live.viewmodels import validation_reads as vr
    with _validation_context([]):
        from nanometa_live.viewmodels import validation as vv
        from tests.validation_trees import config_for
        view = vv.gather_validation(
            config=config_for(main_dir), backend_status={"running": False},
            sample=sample, main_dir=main_dir, profile=_NCBI_FLAGS)
        row = next(r for r in view.rows if r.method_class == "blast"
                   and r.taxid == taxid)
        return vr.gather_reads(row=row, main_dir=main_dir,
                               breadth_from=vr.coverage_row_for(view.rows, row))


def _sampled_tree(results: Path) -> str:
    """One BLAST result of 6,000 reads: more than the table's 5,000."""
    from tests.validation.generate_synthetic_data import _blast_tsv_lines
    from tests.validation_trees import _backdate
    blast = results / "validation" / "blast"
    blast.mkdir(parents=True)
    (blast / "barcode01_taxid1280.blast.tsv").write_text(
        "\n".join(_blast_tsv_lines(6000, 97.0, seed=11)) + "\n")
    (blast / "barcode01_taxid1280.blast_stats.json").write_text(json.dumps(
        {"sample_id": "barcode01", "taxid": 1280, "total_reads": 6200}))
    _backdate(results)
    return str(results)


def validation_fixtures(root: Path) -> Dict[str, dict]:
    """The page of every sample and of one, the single-batch view, each
    diagnosis, BLAST not run, a sample without results, a failed check and
    the error state; the per-read detail with its page, sampled, without
    reads and unreadable."""
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_reads as vr
    from tests import validation_trees as vt

    def tree(name: str, writer) -> str:
        results = root / f"validation_{name}" / "results"
        writer(results)
        return str(results)

    synthetic = tree("synthetic", vt.write_synthetic)
    mm2 = tree("minimap2", vt.write_minimap2_only)
    failed = tree("failed", vt.write_failed_tsv)
    sampled = _sampled_tree(root / "validation_sampled" / "results")
    empty = root / "validation_empty" / "results"
    empty.mkdir(parents=True)
    empty = str(empty)

    class Broken:
        def get_validation_results(self, **kwargs):
            raise OSError("the validation folder could not be read")

    watched = _VALIDATION_ENTRIES
    present = _ReferenceDatabases()
    views = {
        "populated": _validation_view(synthetic, None),
        "one_sample": _validation_view(synthetic, "barcode01"),
        "batch": _validation_view(synthetic, None, view_mode="batch",
                                  batch="1"),
        "sample_without_results": _validation_view(synthetic, "barcode04"),
        "blast_not_run": _validation_view(mm2, None, method="minimap2"),
        "failed": _validation_view(failed, None),
        "disabled": _validation_view(synthetic, None,
                                     blast_validation=False),
        "no_folder": _validation_view(
            str(root / "validation_never" / "results"), None),
        "no_species": _validation_view(empty, None),
        "missing_databases": _validation_view(
            empty, None, entries=watched,
            databases=_ReferenceDatabases(missing=(1280,))),
        "running_realtime": _validation_view(
            empty, None, entries=watched, databases=present, running=True,
            processing_mode="realtime"),
        "waiting": _validation_view(empty, None, entries=watched,
                                    databases=present),
    }
    with patch.object(vv, "get_validation_parser", lambda main_dir: Broken()):
        views["error"] = _validation_view(synthetic, None)
    reads = {
        "ok": _validation_reads(synthetic, "barcode01", 1773),
        "borrowed_coverage": _validation_reads(synthetic, "barcode05", 263),
        "sampled": _validation_reads(sampled, "barcode01", 1280),
        "no_reads": _validation_reads(synthetic, "barcode03", 562),
        "error": _validation_reads(failed, "barcode01", 562),
    }
    assert views["error"].state == vv.STATE_ERROR
    assert reads["error"].state == vr.STATE_ERROR
    assert reads["sampled"].sampled_note
    out = {f"validation.{name}": validation_body(view)
           for name, view in views.items()}
    out.update({f"validation_reads.{name}": validation_reads_body(view)
                for name, view in reads.items()})
    return out


# --------------------------------------------------------------------------- #
# Validation: Genome Coverage and Consensus (plan 3f)
# --------------------------------------------------------------------------- #

@contextlib.contextmanager
def _coverage_context(entries=()) -> Iterator[None]:
    """``_validation_context`` with the coverage and consensus modules'
    warnings silenced too."""
    from nanometa_live.core.parsers import paf_coverage_parser
    from nanometa_live.viewmodels import validation_consensus as vcons
    from nanometa_live.viewmodels import validation_coverage_detail as vcd
    with _validation_context(list(entries)), \
            patch.object(vcd.logger, "disabled", True), \
            patch.object(vcons.logger, "disabled", True), \
            patch.object(paf_coverage_parser.logger, "disabled", True), \
            patch.object(logging.getLogger(
                "nanometa_live.core.parsers.consensus_parser"), "disabled", True):
        yield


def _coverage_body(main_dir: str, sample: Optional[str], *,
                   view_mode: str = "cumulative", batch=None, **config: Any):
    """``GET /validation/coverage``'s body: the section of the Validation
    view the route builds."""
    from nanometa_live.api.models import ValidationCoverageResponse
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels.validation_coverage import coverage_section
    from tests.validation_trees import config_for
    full = config_for(main_dir or "/nonexistent", **config)
    with _coverage_context():
        view = vv.gather_validation(
            config=full, backend_status={"running": False}, sample=sample,
            main_dir=main_dir, view_mode=view_mode, batch=batch,
            profile=_NCBI_FLAGS)
        section = coverage_section(view, full)
    return ValidationCoverageResponse.from_view(
        EPOCH, RESULTS_DIR, view, section).model_dump(mode="json")


def _coverage_detail_body(main_dir: str, sample: str, taxid: int, *,
                          min_mapq: int = 0, depth: int = 10, batch=None):
    """``GET /samples/{sample}/validation/{taxid}/coverage``'s body."""
    from nanometa_live.api.models import ValidationCoverageDetailResponse
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels.validation_coverage_detail import (
        gather_coverage_detail)
    from nanometa_live.viewmodels.validation_texts import coverage_rows
    from tests.validation_trees import config_for
    with _coverage_context():
        view = vv.gather_validation(
            config=config_for(main_dir), backend_status={"running": False},
            sample=sample, main_dir=main_dir,
            view_mode="batch" if batch else "cumulative", batch=batch,
            profile=_NCBI_FLAGS)
        row = next(r for r in coverage_rows(view.rows) if r.taxid == taxid)
        detail = gather_coverage_detail(row=row, main_dir=main_dir,
                                        min_mapq=min_mapq, depth=depth,
                                        batch=batch)
    return ValidationCoverageDetailResponse.from_view(
        EPOCH, RESULTS_DIR, detail).model_dump(mode="json")


def _consensus_body(main_dir: str, sample: Optional[str], **config: Any):
    """``GET /validation/consensus``'s body."""
    from nanometa_live.api.models import ValidationConsensusResponse
    from nanometa_live.viewmodels.validation_consensus import gather_consensus
    from tests.validation_trees import config_for
    with _coverage_context():
        view = gather_consensus(
            config=config_for(main_dir or "/nonexistent", **config),
            backend_status={"running": False}, sample=sample,
            main_dir=main_dir, profile=_NCBI_FLAGS)
    return ValidationConsensusResponse.from_view(
        EPOCH, RESULTS_DIR, view).model_dump(mode="json")


def validation_coverage_fixtures(root: Path) -> Dict[str, dict]:
    """The coverage section of every sample and of one, the single-batch
    view, coverage not run, none confirmed, a sample without results, two
    diagnoses and the error state; the detail of a whole-genome result, an
    amplicon, every alignment below the filter, no PAF, a batch's PAF and a
    PAF that cannot be read; the consensus of every sample and of one (a
    masked share above 10%, a result without a consensus), not generated, a
    sample without one, two diagnoses and the error state."""
    from nanometa_live.viewmodels import validation as vv
    from nanometa_live.viewmodels import validation_consensus as vcons
    from tests import validation_trees as vt

    def tree(name: str, writer) -> str:
        results = root / f"validation_{name}" / "results"
        writer(results)
        return str(results)

    cov = tree("coverage", vt.write_coverage_states)
    blast_only = tree("blast_only", vt.write_gtdb)
    cons = tree("consensus", vt.write_consensus_cases)
    mm2 = tree("consensus_none", vt.write_minimap2_only)
    never = str(root / "validation_never" / "results")

    class Broken:
        def get_validation_results(self, **kwargs):
            raise OSError("the validation folder could not be read")

    out = {f"validation_coverage.{name}": body for name, body in {
        "populated": _coverage_body(cov, None),
        "one_sample": _coverage_body(cov, "barcode01"),
        "batch": _coverage_body(cov, None, view_mode="batch", batch="1"),
        "not_run": _coverage_body(blast_only, None, method="blast"),
        "none_confirmed": _coverage_body(cov, "barcode03"),
        "sample_without_results": _coverage_body(cov, "barcode99"),
        "disabled": _coverage_body(cov, None, blast_validation=False),
        "no_folder": _coverage_body(never, None),
    }.items()}
    with patch.object(vv, "get_validation_parser", lambda main_dir: Broken()):
        out["validation_coverage.error"] = _coverage_body(cov, None)
    out.update({f"validation_coverage_detail.{name}": body for name, body in {
        "whole_genome": _coverage_detail_body(cov, "barcode01", 1773),
        "amplicon": _coverage_detail_body(cov, "barcode05", 263),
        "filtered": _coverage_detail_body(cov, "barcode05", 562, min_mapq=10),
        "no_paf": _coverage_detail_body(cov, "barcode04", 1773),
        "batch": _coverage_detail_body(cov, "barcode01", 1773, batch="1"),
        "error": _coverage_detail_body(cov, "barcode04", 1639),
    }.items()})
    out.update({f"validation_consensus.{name}": body for name, body in {
        "populated": _consensus_body(cons, None),
        "one_sample": _consensus_body(cons, "barcode02"),
        "not_generated": _consensus_body(mm2, None, method="minimap2"),
        "sample_without_results": _consensus_body(cons, "barcode99"),
        "disabled": _consensus_body(cons, None, blast_validation=False),
        "no_folder": _consensus_body(never, None),
    }.items()})
    with patch.object(vcons, "collect_consensus_results",
                      side_effect=OSError("the consensus folder could not be read")):
        out["validation_consensus.error"] = _consensus_body(cons, None)
    states = {name: body.get("detail", {}).get("state") for name, body in out.items()}
    assert states["validation_coverage_detail.filtered"] == "filtered"
    assert states["validation_coverage_detail.error"] == "error"
    assert out["validation_consensus.error"]["consensus"]["state"] == "error"
    return out


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #

@contextlib.contextmanager
def _isolated_environment() -> Iterator[Path]:
    """A temporary folder, with the operator's Start override unset and the
    local time zone set to UTC: a view writes a time as local time
    (``generated_at_text``, a notice's ``at_text``), and the files must not
    depend on the zone of the machine that wrote them."""
    saved = os.environ.pop("NANOMETA_ALLOW_NOT_READY", None)
    saved_tz = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    try:
        with tempfile.TemporaryDirectory(prefix="nm-fixtures-") as tmp:
            yield Path(tmp)
    finally:
        if saved is not None:
            os.environ["NANOMETA_ALLOW_NOT_READY"] = saved
        if saved_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = saved_tz
        time.tzset()


@contextlib.contextmanager
def _loader_caps_kept() -> Iterator[None]:
    """Restore the loaders' cache caps on exit. Sample detection on the
    96-sample QC tree raises them, and they only grow
    (``set_cache_capacity``), so a build inside a test process would leave
    them raised for the tests after it."""
    from nanometa_live.core.utils import classification_loaders, loader_utils
    caps = (loader_utils.CACHE_MAX_ENTRIES,
            classification_loaders._REPORT_FRAME_CACHE_MAX)
    try:
        yield
    finally:
        (loader_utils.CACHE_MAX_ENTRIES,
         classification_loaders._REPORT_FRAME_CACHE_MAX) = caps


# --------------------------------------------------------------------------- #
# Run control and jobs
# --------------------------------------------------------------------------- #

#: A readiness result with nothing failing, and one with a critical failure.
RUN_CONTROL_READY: Dict[str, Any] = {
    "ready": True,
    "summary": {"total": 1, "passed": 1, "failed": 0,
                "critical_failures": 0, "warnings": 0},
    "checks": [{"name": "Kraken2 Database", "passed": True,
                "severity": "critical", "message": "Database found"}],
    "computed_at": READINESS_COMPUTED_AT, "error": None,
}
RUN_CONTROL_FAILING: Dict[str, Any] = {
    "ready": False,
    "summary": {"total": 1, "passed": 0, "failed": 1,
                "critical_failures": 1, "warnings": 0},
    "checks": [{"name": "Kraken2 Database", "passed": False,
                "severity": "critical",
                "message": "Database not found at /db/k2"}],
    "computed_at": READINESS_COMPUTED_AT, "error": None,
}
#: The configuration the run-control fixtures plan for.
RUN_CONTROL_CONFIG: Dict[str, Any] = {
    "analysis_name": "demo", "results_dir_override": RESULTS_DIR,
    "nanopore_output_directory": "/data/in", "kraken_db": "/db/k2",
    "processing_mode": "batch", "sample_handling": "by_barcode",
}
#: Job records: ids and times are fixed here, the texts are the routes'.
JOB_ID = "0123456789abcdef0123456789abcdef"
JOB_STARTED_AT = "2026-12-01T08:00:00+00:00"
JOB_ENDED_AT = "2026-12-01T08:00:31+00:00"


class _PlanBackend:
    """The backend facts ``plan_start`` reads, fixed per case; no folder
    is read and nothing is launched."""

    def __init__(self, *, found=(), record=False, input_match=None,
                 watchlist_match=None, diff=(), transition=False,
                 orphan=False):
        self.found, self.record, self.input_match = found, record, input_match
        self.watchlist_match, self.diff = watchlist_match, diff
        self.transition, self.orphan = transition, orphan

    @staticmethod
    def _orphan_message(orphan):
        from nanometa_live.core.workflow.backend_manager import BackendManager
        return BackendManager._orphan_message(orphan)

    def transition_in_progress(self):
        return self.transition

    def read_orphan_run(self, outdir):
        if not self.orphan:
            return None
        return {"nextflow_pid": 4242,
                "nextflow_started_at": "2026-11-30T10:00:00",
                "results_dir": outdir,
                "lock_file": f"{outdir}/.nanometa.lock"}

    def detect_existing_results(self, outdir):
        return list(self.found)

    def read_run_metadata(self, outdir):
        return {"written_at": "2026-11-30T09:00:00"} if self.record else None

    def fingerprint_matches(self, outdir, config):
        return self.input_match

    def watchlist_matches(self, outdir):
        return self.watchlist_match

    def analysis_settings_diff(self, outdir, config):
        return list(self.diff)


def _plan(backend=None, *, config=RUN_CONTROL_CONFIG, state=None,
          readiness_for=None, status=None, **decision):
    from nanometa_live.viewmodels.run_control import plan_start
    held = _readiness_for(readiness_for or config,
                          state or RUN_CONTROL_READY)
    return plan_start(config=config, status=status or {"running": False},
                      readiness=held, entries=[], backend=backend or _PlanBackend(),
                      **decision)


def _import_running_plan():
    """The plan of a Start while a bundle import holds the preparation lock
    of a scratch installation."""
    from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
    from nanometa_live.core.workflow.preparation_state import preparation_lock
    with tempfile.TemporaryDirectory() as data_dir:
        with preparation_lock(Path(data_dir), "v2", IMPORT_WHAT):
            return _plan(config=dict(RUN_CONTROL_CONFIG, data_dir=data_dir))


def _validation_running_plan():
    """The plan of a Start while an on-demand validation holds the
    validation lock of a scratch installation."""
    from nanometa_live.core.workflow.validation_lock import validation_lock
    with tempfile.TemporaryDirectory() as data_dir:
        with validation_lock(Path(data_dir), holder="dash",
                             organism="Francisella tularensis"):
            return _plan(config=dict(RUN_CONTROL_CONFIG, data_dir=data_dir))


def _decided(backend, decision):
    """The plan of ``decision`` for the collision a first press showed."""
    shown = _plan(backend).collision
    return _plan(backend, decision=decision, decided_outdir=shown.outdir,
                 decided_key=shown.key)


def _job(kind: str, state: str, *, progress=None, outcome=None,
         cancellable=False):
    from nanometa_live.api.jobs import JobView
    ended = state in ("done", "failed", "cancelled")
    return JobView(id=JOB_ID, kind=kind, state=state, progress_text=progress,
                   outcome_text=outcome, started_at=JOB_STARTED_AT,
                   ended_at=JOB_ENDED_AT if ended else None,
                   cancellable=cancellable)


def _job_body(view) -> Dict[str, Any]:
    from pydantic import TypeAdapter
    from nanometa_live.api.jobs import JobView
    adapter = TypeAdapter(JobView)
    return adapter.dump_python(view, mode="json")


def run_control_fixtures() -> Dict[str, dict]:
    from nanometa_live.api.models import (
        CollisionView, RefusalView, RunStartResponse, RunStopResponse)
    from nanometa_live.api.run_control import unexpected_refusal
    from nanometa_live.viewmodels.run_control import plan_stop

    def start(plan) -> Dict[str, Any]:
        if plan.kind == "refuse":
            body = RunStartResponse(epoch=EPOCH, outdir=None, job=None,
                                    collision=None,
                                    refusal=RefusalView.from_view(plan.refusal))
        elif plan.kind == "collision":
            body = RunStartResponse(
                epoch=EPOCH, outdir=plan.outdir, job=None,
                collision=CollisionView.from_view(plan.collision), refusal=None)
        else:
            body = RunStartResponse(epoch=EPOCH, outdir=plan.outdir,
                                    job=_job("start", "queued"),
                                    collision=None, refusal=None)
        return body.model_dump(mode="json")

    def stop(refusal) -> Dict[str, Any]:
        return RunStopResponse(
            epoch=EPOCH, job=None if refusal else _job("stop", "queued"),
            refusal=RefusalView.from_view(refusal) if refusal else None,
        ).model_dump(mode="json")

    found = ("kraken2", "fastp", "validation")
    recorded = dict(found=found, record=True, input_match=True,
                    watchlist_match=False,
                    diff=[("Kraken2 confidence", 0.05, 0.3),
                          ("Maximum read length", None, 50000)])
    no_record = dict(found=found)
    other_input = dict(found=found, record=True, input_match=False)
    with patch("nanometa_live.app.utils.outdir_resolution.resolve_run_outdir",
               return_value=""):
        no_folder = _plan(config={k: v for k, v in RUN_CONTROL_CONFIG.items()
                                  if k != "results_dir_override"})
    other = dict(RUN_CONTROL_CONFIG, kraken_db="/db/other")
    out = {
        "start_job": start(_plan()),
        "start_collision": start(_plan(_PlanBackend(**recorded))),
        "start_collision_no_record": start(_plan(_PlanBackend(**no_record))),
        "start_collision_input_differs": start(
            _plan(_PlanBackend(**other_input))),
        # A decision on a description that changed since the dialog opened
        # is answered with the new one and says so (``notice``).
        "start_collision_changed": start(_plan(
            _PlanBackend(**recorded), decision="archive",
            decided_outdir=_plan(_PlanBackend(**recorded)).collision.outdir,
            decided_key="0" * 16)),
        "start_refused_no_config": start(_plan(config=None,
                                               readiness_for=RUN_CONTROL_CONFIG)),
        "start_refused_not_ready": start(_plan(state=RUN_CONTROL_FAILING)),
        "start_refused_readiness_other_config": start(
            _plan(readiness_for=other)),
        "start_refused_visualization_only": start(_plan(
            config=dict(RUN_CONTROL_CONFIG, visualization_only=True))),
        "start_refused_in_progress": start(_plan(_PlanBackend(transition=True))),
        "start_refused_running": start(_plan(status={"running": True})),
        "start_refused_orphan": start(_plan(_PlanBackend(orphan=True))),
        "start_refused_import_running": start(_import_running_plan()),
        "start_refused_validation_running": start(_validation_running_plan()),
        "start_refused_no_folder": start(no_folder),
        "start_refused_resume_without_record": start(
            _decided(_PlanBackend(**no_record), "continue")),
        "start_refused_input_differs": start(
            _decided(_PlanBackend(**other_input), "continue")),
        "start_refused_not_understood": start(_plan(decision="maybe")),
        "start_refused_unexpected": RunStartResponse(
            epoch=EPOCH, outdir=None, job=None, collision=None,
            refusal=unexpected_refusal("start", RuntimeError())
        ).model_dump(mode="json"),
        "stop_job": stop(None),
        "stop_refused_not_running": stop(plan_stop(
            status={"running": False}, backend=_PlanBackend())),
        "stop_refused_in_progress": stop(plan_stop(
            status={"running": True}, backend=_PlanBackend(transition=True))),
        "stop_refused_unexpected": RunStopResponse(
            epoch=EPOCH, job=None, refusal=unexpected_refusal("stop", KeyError())
        ).model_dump(mode="json"),
    }
    return {f"run_control.{name}": body for name, body in out.items()}


# --------------------------------------------------------------------------- #
# Configuration (plan 4b)
# --------------------------------------------------------------------------- #

#: A configuration whose folders are fixed texts (no file of this machine is
#: named, and none is read: the folders do not exist).
CONFIGURATION: Dict[str, Any] = {
    "analysis_name": "demo", "project_dir": "/data/project",
    "data_dir": "/data/nanometa", "genome_cache_dir": "/data/nanometa",
    "nanopore_output_directory": "/data/reads", "kraken_db": "/data/kraken2",
    "results_dir_override": "", "sample_handling": "by_barcode",
    "processing_mode": "batch", "negative_control_samples": ["barcode02"]}
CONFIG_VERSION = "0a1b2c3d-4"


class _ConfigHub:
    """The hub snapshot a configuration view reads: the run status and the
    sample names."""

    def __init__(self, running: bool = False) -> None:
        from types import SimpleNamespace
        self._snap = SimpleNamespace(
            epoch=EPOCH, status={"running": running},
            samples=[SimpleNamespace(name=n) for n in ("barcode01", "barcode02")])

    def snapshot(self):
        return self._snap


def _config_answer(result, *, running: bool = False) -> Dict[str, Any]:
    from nanometa_live.api.configuration import ConfigurationRoutes
    _code, body = ConfigurationRoutes(_ConfigHub(running), None).answer(result)
    return body.model_dump(mode="json")


def configuration_fixtures() -> Dict[str, dict]:
    """``GET``/``PUT /config`` and the other write routes' answers."""
    from nanometa_live.api.config_service import (
        STALE_MESSAGE, STALE_TITLE, ServiceResult)
    from nanometa_live.api.configuration import READ_FAILED, ConfigurationRoutes
    from nanometa_live.api.models.configuration import ConfigRefusalView
    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.viewmodels.configuration_apply import (
        FOLDERS_NOT_APPLIED, ConfigRefusal, apply_notice, parse_config_values)

    base = dict(default_config(), **CONFIGURATION)

    def ok(config, notice=None, running=False):
        return _config_answer(ServiceResult(ok=True, config=config,
                                            version=CONFIG_VERSION, notice=notice),
                              running=running)

    _built, refusal = parse_config_values(
        {"update_interval_seconds": "abc", "e_val_cutoff": "0",
         "gui_port": "80"}, base, check_unedited_folders=False)
    held = dict(base, processing_mode="realtime", pipeline_profile="apptainer",
                pipeline_source="https://github.com/example/nanometanf.git",
                sample_handling="single_sample", sample_name="patient7",
                kraken2_enable_incremental=False)
    title, message, level = apply_notice(base, pinned=True)
    out = {
        "default": ok(base),
        "applied": ok(base, apply_notice(base, pinned=False)),
        "run_pinned": ok(base, (title, f"{message} {FOLDERS_NOT_APPLIED}", level),
                         running=True),
        "held_values_realtime": ok(held),
        "offline": ok(dict(base, offline_mode=True), (
            "Offline mode enabled",
            "Network calls are now disabled; using local caches only.", "info")),
        "refused": _config_answer(ServiceResult(
            ok=False, config=base, version=CONFIG_VERSION, refusal=refusal)),
        "stale": _config_answer(ServiceResult(
            ok=False, config=base, version=CONFIG_VERSION, stale=True,
            refusal=ConfigRefusal(STALE_TITLE, STALE_MESSAGE, "warning", {}))),
        "cannot_delete": _config_answer(ServiceResult(
            ok=False, config=base, version=CONFIG_VERSION,
            refusal=ConfigRefusal("Cannot Delete",
                                  "The auto-save configuration cannot be deleted.",
                                  "warning", {}))),
    }
    # A read that raised: the refusal names the exception's type only.
    _code, error = ConfigurationRoutes(_ConfigHub(), None)._refused(
        ConfigRefusalView(title="Error", message=READ_FAILED.format(
            kind="RuntimeError"), level="danger", fields={}))
    out["error"] = error.model_dump(mode="json")
    return {f"configuration.{name}": body for name, body in out.items()}


def config_presets_fixtures() -> Dict[str, dict]:
    """``GET /config/presets``: none saved, and three."""
    from nanometa_live.api.configuration import ConfigurationRoutes

    class Service:
        def __init__(self, listed):
            self.listed = listed

        def presets(self):
            return self.listed

    def body(listed):
        return ConfigurationRoutes(None, Service(listed)).presets().model_dump(
            mode="json")

    return {"config_presets.empty": body(()),
            "config_presets.listed": body((
                ("last-session", "2026-12-02 10:15:00"),
                ("Field kit", "2026-12-01 16:40:12"),
                ("Barcelona exercise", "2026-10-14 08:02:55")))}


#: The folder the export fixtures write into, and the subfolder one wrote.
EXPORT_FOLDER = RESULTS_DIR + "/reports"
EXPORT_SUBFOLDER = EXPORT_FOLDER + "/nanometa_report_2026-12-01_08-00-31"


#: A watchlist that was read, and one whose load failed.
_LOAD_ERROR = "OSError: [Errno 5] Input/output error"


def _export_watchlists():
    from nanometa_live.core.export.report_inputs import WatchlistInput
    return WatchlistInput({}, None), WatchlistInput(None, _LOAD_ERROR)


def _export_views() -> Dict[str, Any]:
    """The export jobs of the fixtures: running, done (screened and not
    screened), failed on a full disk, and cancelled."""
    from nanometa_live.api.exports import FAILED_SHORT, written_outcome_short
    from nanometa_live.api.jobs import CANCELLED_TEXT
    progress = "Copying raw result files: kraken2 (1 of 4)... (10%)"
    screened, not_screened = _export_watchlists()
    done = written_outcome_short(screened, None)
    unscreened = written_outcome_short(not_screened, None)
    full = FAILED_SHORT.format(type="OSError")
    return {
        "export_running": _job("export", "running", progress=progress,
                               cancellable=True),
        "export_done": _job("export", "done", progress="Done. (100%)",
                            outcome=done, cancellable=True),
        "export_done_not_screened": _job(
            "export", "done", progress="Done. (100%)", outcome=unscreened,
            cancellable=True),
        "export_failed_disk_full": _job("export", "failed", progress=progress,
                                        outcome=full, cancellable=True),
        "export_cancelled": _job("export", "cancelled", progress=progress,
                                 outcome=CANCELLED_TEXT, cancellable=True),
    }


def job_fixtures() -> Dict[str, dict]:
    from nanometa_live.api.app import ALREADY_ENDED, NOT_CANCELLABLE
    from nanometa_live.api.jobs import type_failure_text
    from nanometa_live.api.models import JobCancelRefusal, JobsResponse
    from nanometa_live.api.run_control import START_PROGRESS, STOP_PROGRESS
    from nanometa_live.core.workflow.bundle_manager import COPY_NOT_CANCELLABLE
    views = {
        "queued": _job("start", "queued"),
        "running": _job("stop", "running", progress=STOP_PROGRESS),
        "done": _job("start", "done", progress=START_PROGRESS,
                     outcome="Backend started successfully with profile: conda"),
        "failed": _job("start", "failed", progress=START_PROGRESS,
                       outcome=type_failure_text("start", "RuntimeError")),
        **_export_views(),
        **_watchlist_job_views(),
        **_preparation_job_views(),
        **_deployment_job_views(),
        **_on_demand_job_views(),
    }
    out = {f"jobs.{name}": _job_body(view) for name, view in views.items()}
    out["jobs.list"] = JobsResponse(jobs=list(views.values())).model_dump(
        mode="json")
    out["jobs.cancel_refused_not_cancellable"] = JobCancelRefusal(
        code="not_cancellable",
        detail=NOT_CANCELLABLE.format(kind="start")).model_dump(mode="json")
    out["jobs.cancel_refused_copying"] = JobCancelRefusal(
        code="not_cancellable", detail=COPY_NOT_CANCELLABLE).model_dump(
            mode="json")
    out["jobs.cancel_refused_ended"] = JobCancelRefusal(
        code="ended", detail=ALREADY_ENDED.format(kind="export")).model_dump(
            mode="json")
    return out


def _export_status_fixtures() -> Dict[str, dict]:
    """``GET /exports/{export_id}`` (this machine only): the full sentences."""
    from nanometa_live.api import exports as ex
    from nanometa_live.api.jobs import CANCELLED_TEXT
    from nanometa_live.api.models import ExportStatus
    screened, not_screened = _export_watchlists()
    sub = Path(EXPORT_SUBFOLDER)
    cases = {
        "running": ("running", None, ex.EXPORT_RUNNING),
        "done": ("done", EXPORT_SUBFOLDER,
                 ex.written_outcome(sub, screened, None)),
        "done_not_screened": ("done", EXPORT_SUBFOLDER,
                              ex.written_outcome(sub, not_screened, None)),
        "done_no_report_read": ("done", EXPORT_SUBFOLDER, ex.written_outcome(
            sub, screened, None, no_report=True)),
        "failed_disk_full": ("failed", None, ex.destination_failure(
            EXPORT_FOLDER, OSError(28, "No space left on device"))),
        "cancelled": ("cancelled", None, CANCELLED_TEXT),
    }
    return {f"exports.status_{name}": ExportStatus(
        export_id="Zm9yLWZpeHR1cmVzLW9ubHk", state=state, folder=folder,
        report_available=folder is not None, sentence=sentence).model_dump(
            mode="json") for name, (state, folder, sentence) in cases.items()}


def export_fixtures() -> Dict[str, dict]:
    """``POST /exports`` answers and ``GET /exports/defaults``."""
    from nanometa_live.api import exports as ex
    from nanometa_live.api.jobs import type_failure_text
    from nanometa_live.api.models import (
        ExportDefaults, ExportRunning, ExportStarted)
    started = ExportStarted(
        export_id="Zm9yLWZpeHR1cmVzLW9ubHk", folder=EXPORT_FOLDER,
        job=_job("export", "queued", cancellable=True))
    refusals = {
        "no_results": ex.NO_KRAKEN_REPORT.format(path=RESULTS_DIR),
        "folder_missing": ex.FOLDER_MISSING,
        "folder_relative": ex.FOLDER_RELATIVE.format(text="exports"),
        "folder_in_copied": ex.FOLDER_IN_COPIED.format(
            path=RESULTS_DIR + "/kraken2/out", source=RESULTS_DIR + "/kraken2"),
        "folder_not_folder": ex.FOLDER_NOT_FOLDER.format(
            path="/Volumes/USB/notes.txt"),
        "folder_not_writable": ex.FOLDER_NOT_WRITABLE.format(
            path="/Volumes/USB"),
        "busy": ex.BUSY.format(folder=EXPORT_FOLDER),
        "not_understood": ex.NOT_UNDERSTOOD,
        "unexpected": type_failure_text("export", "RuntimeError"),
    }
    out = {"exports.started": started.model_dump(mode="json"),
           **_export_status_fixtures(),
           "exports.defaults": ExportDefaults(
               folder=EXPORT_FOLDER, results_dir=RESULTS_DIR).model_dump(
                   mode="json"),
           "exports.defaults_no_results": ExportDefaults(
               folder="", results_dir="").model_dump(mode="json"),
           "exports.defaults_running": ExportDefaults(
               folder=EXPORT_FOLDER, results_dir=RESULTS_DIR,
               running=ExportRunning(
                   export_id="Zm9yLWZpeHR1cmVzLW9ubHk",
                   job_id=JOB_ID,
                   folder=EXPORT_FOLDER)).model_dump(mode="json")}
    for code, detail in refusals.items():
        out[f"exports.refusal_{code}"] = ex._refusal(code, detail).model_dump(
            mode="json")
    return out


# --------------------------------------------------------------------------- #
# Watchlist (plan 4d, Task 7)
# --------------------------------------------------------------------------- #

def _wl_list(name: str, pathogens: List[Dict[str, Any]],
             description: str = "") -> Dict[str, Any]:
    return {"version": "2.0", "metadata": {"name": name,
                                           "description": description},
            "pathogens": pathogens}


def _wl_pathogen(name: str, taxid: int, threat: str, **extra: Any
                 ) -> Dict[str, Any]:
    return {"name": name, "taxid_ncbi": taxid, "threat_level": threat,
            **extra}


#: Two shipped-style lists (a stand-in for the package's built-in folder,
#: so the fixtures do not follow edits of the shipped lists), a project
#: list and an operator's import of 28 entries (two pages).
_WL_BUILTIN = {
    "clinical_pathogens": _wl_list("Clinical Pathogens", [
        _wl_pathogen("Francisella tularensis", 263, "critical", bsl_level=3,
                     common_name="Tularemia", organism_type="bacteria",
                     category="bioagent"),
        _wl_pathogen("Bacillus anthracis", 1392, "critical", bsl_level=3,
                     db_taxid=4005020, common_name="Anthrax",
                     organism_type="bacteria", category="bioagent",
                     annotation="spore former",
                     notes="GTDB files this as Bacillus_A anthracis."),
        _wl_pathogen("Escherichia coli", 562, "moderate", bsl_level=2,
                     category="enteric"),
    ], "Common clinical pathogens"),
    "foodborne": _wl_list("Foodborne", [
        _wl_pathogen("Listeria monocytogenes", 1639, "high", bsl_level=2,
                     category="foodborne"),
    ], "Foodborne pathogens"),
}
_WL_PROJECT = {"field_agents": _wl_list("Field agents", [
    _wl_pathogen("Yersinia pestis", 632, "critical", bsl_level=3)])}
_WL_IMPORTED = _wl_list("Imported survey", [
    _wl_pathogen(f"Surveyus organismus{i:02d}", 95000 + i,
                 ("high", "moderate", "low")[i % 3], category="survey")
    for i in range(28)], "An operator's import")
#: The service version every watchlist fixture states.
WL_BOOT_ID = "f1x7u4e0"


@contextlib.contextmanager
def _watchlist_project(root: Path, *, broken: bool = False):
    """A project with the lists above, an installed watchlist service and
    the process's singletons restored afterwards."""
    import yaml as _yaml
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.core.watchlist import service as wsvc
    from nanometa_live.core.watchlist import watchlist_loader as wloader
    from nanometa_live.core.watchlist import watchlist_manager as wmanager

    folder = Path(tempfile.mkdtemp(prefix="wl-", dir=root))
    project, data = folder / "project", folder / "data"
    builtin = folder / "approot" / "core" / "config" / "data" / "watchlists"
    user = project / ".nanometa" / "watchlists"
    for path in (project / "watchlists", builtin, user, data):
        path.mkdir(parents=True)
    for list_id, doc in _WL_BUILTIN.items():
        (builtin / f"{list_id}.yaml").write_text(_yaml.safe_dump(doc))
    for list_id, doc in _WL_PROJECT.items():
        (project / "watchlists" / f"{list_id}.yaml").write_text(
            _yaml.safe_dump(doc))
    (user / "imported_survey.yaml").write_text(_yaml.safe_dump(_WL_IMPORTED))
    if broken:
        (user / "broken.yaml").write_text(_yaml.safe_dump(_wl_list(
            "Broken", [{"name": "X", "taxid_ncbi": "not a number",
                        "threat_level": "apocalyptic"}])))

    saved_env = {k: os.environ.get(k)
                 for k in ("NANOMETA_DATA_DIR", "NANOMETA_PROJECT_DIR")}
    saved = (wloader._watchlist_loader, wmanager._watchlist_loader,
             wmanager._watchlist_manager, wsvc._service,
             taxid_mapping._mapping_collection)
    os.environ["NANOMETA_DATA_DIR"] = str(data)
    os.environ["NANOMETA_PROJECT_DIR"] = str(project)
    # The manager module keeps its own reference to the loader.
    wloader._watchlist_loader = wmanager._watchlist_loader = \
        wloader.WatchlistLoader(app_root=folder / "approot", user_dir=user)
    wmanager._watchlist_manager = None
    taxid_mapping._mapping_collection = None
    try:
        service = wsvc.WatchlistService()
        service._boot_id = WL_BOOT_ID
        service.boot({"project_dir": str(project), "data_dir": str(data),
                      "watchlist": {"enabled": True, "builtin": [
                          "clinical_pathogens", "imported_survey"]}})
        wsvc._service = service
        yield service
    finally:
        (wloader._watchlist_loader, wmanager._watchlist_loader,
         wmanager._watchlist_manager, wsvc._service,
         taxid_mapping._mapping_collection) = saved
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class _Genomes:
    """Which taxids have a genome and a BLAST database on disk."""

    def has_genome(self, taxid):
        return taxid in (263, 1392)

    def has_blast_db(self, taxid):
        return taxid == 263


class _UnreadableGenomes:
    def has_genome(self, taxid):
        raise OSError("genome folder unmounted")

    has_blast_db = has_genome


def _wl_mappings():
    from nanometa_live.core.taxonomy.taxid_mapping import (
        MappingConfidence, TaxidMapping, TaxidMappingCollection)
    collection = TaxidMappingCollection(database_path="/db/kraken2")
    for taxid, db_taxid, name, confidence, method in (
            (263, 4000263, "Francisella tularensis", "exact", "exact_name"),
            (562, None, "", "unmapped", ""),
            (95001, 4095001, "Surveyus organismus01", "fuzzy", "normalised")):
        collection.mappings[taxid] = TaxidMapping(
            ncbi_taxid=taxid, canonical_name=name or "Escherichia coli",
            db_taxid=db_taxid, db_name=name or None,
            confidence=MappingConfidence(confidence), match_score=1.0,
            match_method=method)
    return collection


def _wl_shape(service) -> None:
    """One entry off, a custom species, a verification result."""
    from nanometa_live.core.watchlist.state_file import stable_entry_id
    assert service.set_entries_enabled(
        [stable_entry_id(562, None, "Escherichia coli")], False).ok
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999991,
                               "threat_level": "high", "alert_threshold": 7,
                               "common_name": "fiction",
                               "organism_type": "virus"}).ok
    assert service.apply_verification([{
        "entry_id": stable_entry_id(263, None, "Francisella tularensis"),
        "validated": True, "validation_date": "2026-12-03T10:00:00",
        "ncbi_link": "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/"
                     "wwwtax.cgi?id=263",
        "api_sciname": "Francisella tularensis", "api_rank": "species",
        "lineage": ["Bacteria", "Pseudomonadota", "Gammaproteobacteria"]}]).ok


def watchlist_fixtures(root: Path) -> Dict[str, dict]:
    """``GET /watchlist`` and ``GET /watchlist/lists/{list_id}/entries``."""
    from nanometa_live.api.models.watchlist import (
        WatchlistEntryView, WatchlistListEntriesResponse, WatchlistResponse)
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.core.watchlist.service import StartupNote
    from nanometa_live.viewmodels import watchlist as vw

    def page(service, **kwargs):
        kwargs.setdefault("genome_manager", _Genomes())
        return WatchlistResponse.from_view(
            vw.gather_watchlist(service, **kwargs)).model_dump(mode="json")

    def entries(service, list_id):
        return WatchlistListEntriesResponse(
            list_id=list_id, name=vw.list_name(service, list_id),
            version=service.version,
            entries=[WatchlistEntryView.from_view(e)
                     for e in vw.list_entries(service, list_id)],
            message=None).model_dump(mode="json")

    out: Dict[str, dict] = {}
    with _watchlist_project(root) as service:
        taxid_mapping._mapping_collection = _wl_mappings()
        _wl_shape(service)
        out["watchlist.default"] = page(service)
        out["watchlist.second_page"] = page(service, page="2")
        out["watchlist.switched_off"] = page(service, show="off")
        out["watchlist.no_match"] = page(service, q="no such organism")
        out["watchlist_entries.list_on"] = entries(service, "clinical_pathogens")
        out["watchlist_entries.list_off"] = entries(service, "foodborne")
    with _watchlist_project(root, broken=True) as service:
        service.startup_note = StartupNote(
            source="previous", recovered_from=None, sentence=(
                "The watchlist state file could not be read; it was moved to "
                "watchlist_state.yaml.unreadable-2026-12-03_10-00-00 and its "
                "previous copy is used."))
        service.shared_with_another_instance = True
        out["watchlist.notes"] = page(service, offline=True,
                                      genome_manager=_UnreadableGenomes())
        assert service.set_list_enabled("clinical_pathogens", False).ok
        assert service.set_list_enabled("imported_survey", False).ok
        service.startup_note = None
        service.shared_with_another_instance = False
        out["watchlist.empty"] = page(service)
    out["watchlist.error"] = WatchlistResponse.from_view(
        vw.error_watchlist_view(vw.NO_SERVICE_SENTENCE)).model_dump(mode="json")
    out["watchlist_entries.error"] = WatchlistListEntriesResponse(
        list_id="clinical_pathogens", name="", version="", entries=[],
        message=vw.READ_FAILED.format(kind="OSError")).model_dump(mode="json")
    return out


def watchlist_change_fixtures(root: Path) -> Dict[str, dict]:
    """The answers of the watchlist write routes, made by the routes' own
    handlers over a real service: ``watchlist_changed.*`` (200) and one
    ``watchlist_refusal.*`` (409) per refusal code."""
    from types import SimpleNamespace

    from nanometa_live.api import watchlist as aw
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.core.watchlist import service as wsvc
    from nanometa_live.core.watchlist.state_file import stable_entry_id
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL, raised_alerts

    tularensis = stable_entry_id(263, None, "Francisella tularensis")
    fictiva = stable_entry_id(999991, None, "Examplea fictiva")

    def body(answer, code):
        status, model = answer
        assert status == code, (status, model)
        return model.model_dump(mode="json")

    #: The alerts that the results raise; no report is read for them.
    raised = {"now": EMPTY_ALERT_PANEL}
    hub = SimpleNamespace(snapshot=lambda: SimpleNamespace(
        status={}, dir_seen=True))
    held = SimpleNamespace(effective_config=lambda status: {})

    def set_entries(**body):
        with patch.object(aw, "alerts_now", lambda *_session: raised["now"]):
            return aw._set_entries(hub, held, body)

    out: Dict[str, dict] = {}
    with _watchlist_project(root) as service:
        taxid_mapping._mapping_collection = _wl_mappings()
        _wl_shape(service)
        out["watchlist_changed.list_on"] = body(
            aw._set_list("foodborne", {"enabled": True}), 200)
        out["watchlist_changed.entries_off"] = body(
            set_entries(entry_ids=[tularensis], enabled=False), 200)
        set_entries(entry_ids=[tularensis], enabled=True)
        raised["now"] = raised_alerts([{
            "taxid": 263, "db_taxid": None, "name": "Francisella tularensis",
            "threat_level": "critical", "reads": 34096}])
        star = {"entry_ids": [tularensis], "enabled": False}
        asked = set_entries(**star, confirmed=False)
        out["watchlist_changed.alert_gone"] = body(
            set_entries(**star, confirmed=True), 200)
        opened = wsvc.entry_values(
            service.manager.get_all_entries()[service.key_of(tularensis)])
        out["watchlist_changed.edit_saved"] = body(
            aw._edit(tularensis, {"fields": {"alert_threshold": 25},
                                  "opened": opened}), 200)
        out["watchlist_changed.custom_removed"] = body(
            aw._remove_custom(fictiva), 200)
        out["watchlist_changed.note_dismissed"] = body(aw._dismiss(), 200)
        refusals = {
            "invalid": aw._set_list("foodborne", None),
            "unknown_entry": aw._remove_custom("0" * 20),
            "unknown_list": aw._set_list("no_such_list", {"enabled": True}),
            "not_custom": aw._remove_custom(tularensis),
            "builtin_list": aw._delete_list("clinical_pathogens"),
            "changed_since_opened": aw._edit(tularensis, {
                "fields": {"alert_threshold": 30}, "opened": opened}),
            "not_saved": aw._refusal(wsvc.NOT_SAVED,
                                     aw.NOT_SAVED.format(kind="OSError")),
            "file_not_removed": aw._refusal(
                wsvc.FILE_NOT_REMOVED, wsvc.FILE_NOT_REMOVED_SENTENCE.format(
                    name="Imported list", kind="PermissionError")),
            "confirm_alert": asked,
        }
        for code, answer in refusals.items():
            out[f"watchlist_refusal.{code}"] = body(answer, 409)
    return out


# --------------------------------------------------------------------------- #
# Watchlist jobs (plan 4d, Task 9)
# --------------------------------------------------------------------------- #

def _watchlist_job_views() -> Dict[str, Any]:
    """The watchlist jobs of ``GET /jobs``: an import done (with entries
    without a taxonomy ID) and refused as invalid, a verification running,
    done, done offline and cancelled, and a lookup done."""
    from nanometa_live.api import watchlist_jobs as wj
    from nanometa_live.api.jobs import CANCELLED_TEXT
    both = ["NCBI", "GTDB"]
    running = wj.VERIFYING.format(current=12, total=133, apis="NCBI, GTDB")
    saved = "133 verification results saved."
    return {
        "watchlist_import_done": _job(
            wj.KIND_IMPORT, "done", progress=wj.IMPORT_ACTIVATING,
            outcome=" ".join((wj.IMPORTED.format(verb="Imported",
                                                 name="survey.yaml", count=28),
                              wj._no_taxid_sentence(["Surveyus nameless"])))),
        "watchlist_import_invalid": _job(
            wj.KIND_IMPORT, "failed", progress=wj.IMPORT_VALIDATING,
            outcome=wj._problems_sentence(
                ["Missing 'pathogens' section", "No pathogens defined"],
                "survey.yaml")),
        "watchlist_verify_running": _job(wj.KIND_VERIFY, "running",
                                         progress=running, cancellable=True),
        "watchlist_verify_done": _job(
            wj.KIND_VERIFY, "done", progress=running, cancellable=True,
            outcome=wj.VERIFIED.format(
                validated=131, total=133, sentence=saved,
                detail=wj.api_detail(both, False, 2, {
                    "GTDB": "SSL certificate verification failed"}))),
        "watchlist_verify_done_offline": _job(
            wj.KIND_VERIFY, "done", progress=running, cancellable=True,
            outcome=wj.VERIFIED.format(validated=133, total=133,
                                       sentence=saved,
                                       detail=wj.api_detail(both, True))),
        "watchlist_verify_cancelled": _job(
            wj.KIND_VERIFY, "cancelled", progress=running, cancellable=True,
            outcome=CANCELLED_TEXT),
        "watchlist_lookup_done": _job(
            wj.KIND_LOOKUP, "done", progress=wj.LOOKING_UP.format(
                sources="NCBI and GTDB"),
            outcome=" ".join((wj.FOUND.format(sources="NCBI and GTDB"),
                              wj.api_detail(both, False)))),
    }


#: The operator's watchlist folder as the refusal fixtures name it.
WL_USER_DIR = "/home/operator/project/.nanometa/watchlists"


def watchlist_job_fixtures(root: Path) -> Dict[str, dict]:
    """The job routes' answers: started (202), one refusal (409) per code,
    and ``GET /watchlist/lookups/{job_id}``."""
    from nanometa_live.api import watchlist_jobs as wj
    from nanometa_live.api.models.watchlist import (
        WatchlistJobStarted, WatchlistLookupResponse)
    from nanometa_live.core.taxonomy.taxonomy_api import GTDBResult, NCBIResult
    from nanometa_live.core.watchlist import service as wsvc

    out: Dict[str, dict] = {}
    for name, kind, cancellable in (("import", wj.KIND_IMPORT, False),
                                    ("verify", wj.KIND_VERIFY, True),
                                    ("lookup", wj.KIND_LOOKUP, False)):
        out[f"watchlist_job_started.{name}"] = WatchlistJobStarted(
            job=_job(kind, "queued", cancellable=cancellable)).model_dump(
                mode="json")

    def refusal(code, detail):
        return wj._refused(code, detail)[1].model_dump(mode="json")

    routes = wj.WatchlistJobs(None, None)
    collisions = {}
    with _watchlist_project(root):
        user = str(wj._loader().user_watchlist_dir)
        for name in ("imported_survey.yaml", "clinical_pathogens.yaml"):
            try:
                routes.import_name(name, None)
            except wj._Refusal as refused:
                collisions[refused.code] = refused.detail.replace(
                    user, WL_USER_DIR)
    details = {
        "invalid": wj.BODY_NOT_UNDERSTOOD,
        "invalid_name": wj.INVALID_SUFFIX.format(name="survey.txt"),
        "too_large": wj.TOO_LARGE,
        "builtin_collision": collisions["builtin_collision"],
        "exists": collisions["exists"],
        "no_databases": wj.NO_DATABASES_VERIFY,
        "unknown_entry": wsvc.UNKNOWN_ENTRY_SENTENCE,
        "no_entries": wj.NO_ENTRIES,
        "busy": wj.BUSY,
        "no_service": wsvc.NO_SERVICE_SENTENCE,
        "unexpected": wj.UNEXPECTED.format(kind="RuntimeError"),
    }
    for code, detail in details.items():
        out[f"watchlist_job_refusal.{code}"] = refusal(code, detail)

    ncbi = NCBIResult(taxid=263, sciname="Francisella tularensis",
                      commonname="tularemia", rank="species",
                      lineage=["Bacteria", "Pseudomonadota",
                               "Gammaproteobacteria"], cached_at="-")
    gtdb = GTDBResult(gtdb_taxonomy=("d__Bacteria;p__Pseudomonadota;"
                                     "c__Gammaproteobacteria;"
                                     "s__Francisella tularensis"),
                      species="s__Francisella tularensis",
                      gtdb_link="https://gtdb.ecogenomic.org/searches?s="
                                "Francisella%20tularensis", cached_at="-")
    both = ["NCBI", "GTDB"]
    found, record = wj.lookup_answer({"ncbi_result": ncbi, "gtdb_result": gtdb})
    nothing, empty = wj.lookup_answer({})

    def lookup(state, sentence, candidates=(), held=None, offline=False):
        return WatchlistLookupResponse(
            job_id=JOB_ID, name="Francisella tularensis", state=state,
            sentence=sentence, candidates=list(candidates), lookup=held,
            offline=offline).model_dump(mode="json")

    out["watchlist_lookup.running"] = lookup("running", wj.LOOKUP_RUNNING)
    out["watchlist_lookup.found"] = lookup("done", " ".join((
        wj.FOUND.format(sources="NCBI and GTDB"), wj.api_detail(both, False))),
        found, record)
    out["watchlist_lookup.not_found_offline"] = lookup("done", " ".join((
        wj.NOT_FOUND, wj.api_detail(both, True))), nothing, empty, offline=True)
    out["watchlist_lookup.failed"] = lookup(
        "failed", wj.LOOKUP_FAILED.format(kind="RuntimeError"))
    return out


# --------------------------------------------------------------------------- #
# Preparation (plan 4e, Task 7)
# --------------------------------------------------------------------------- #

#: When every preparation fixture's records finished, and its scan.
PREP_FINISHED_AT = "2026-12-04T09:30:00+00:00"

#: The watchlist of the preparation fixtures: a grafted agent cached under
#: its database taxid, two by their NCBI taxid, and one switched off.
_PREP_ENTRIES = [
    {"name": "Bacillus anthracis", "taxid": 2_057_967_092,
     "db_taxid": 4_005_020, "enabled": True},
    {"name": "Francisella tularensis", "taxid": 263, "db_taxid": None,
     "enabled": True},
    {"name": "Yersinia pestis", "taxid": 632, "db_taxid": None,
     "enabled": True},
    {"name": "Brucella melitensis", "taxid": 29459, "db_taxid": None,
     "enabled": False},
]


class _PrepGenomes:
    """A genome cache: two switched-on genomes present (one with a BLAST
    database), the switched-off organism's and one of no watchlist."""

    def __init__(self, present=((4_005_020, True), (263, False),
                                (29459, True), (562, False))):
        from nanometa_live.core.utils.genome_manager import GenomeMetadata
        self._metadata = {
            taxid: GenomeMetadata(
                taxid=taxid, species_name=f"Organism {taxid}",
                accession=f"GCF_{taxid:09d}.1",
                source="gtdb" if taxid > 4_000_000 else "ncbi",
                kingdom="Bacteria", fasta_path=f"/cache/genomes/{taxid}.fasta",
                file_size=(3 + i) * 1024 * 1024)
            for i, (taxid, _blast) in enumerate(present)}
        self._blast = {taxid for taxid, blast in present if blast}

    def has_genome(self, taxid):
        return taxid in self._metadata

    def has_blast_db(self, taxid):
        return taxid in self._blast


def _prep_records(project_state: Path, records) -> None:
    from dataclasses import replace
    from nanometa_live.core.workflow.preparation_state import write_record
    for record in records:
        write_record(project_state, replace(record, finished_at=PREP_FINISHED_AT))


def _prep_mappings():
    """A scanned database: one exact, one genus-level, one absent."""
    from datetime import datetime, timezone
    from nanometa_live.core.taxonomy.database_profile import (
        DatabaseProfile, Nomenclature)
    from nanometa_live.core.taxonomy.taxid_mapping import (
        MappingConfidence, TaxidMapping, TaxidMappingCollection)
    stamp = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
    collection = TaxidMappingCollection(
        database_path="/db/k2_bioshield", profile=DatabaseProfile(
            taxids_are_ncbi=True, nomenclature=Nomenclature.GTDB,
            detected_by="19/19 reference taxa match; GTDB rank prefixes"),
        created_at=stamp, updated_at=stamp)
    for taxid, db_taxid, name, db_name, confidence in (
            (263, 263, "Francisella tularensis", "Francisella tularensis",
             "exact"),
            (2_057_967_092, 4_005_000, "Bacillus anthracis", "Bacillus_A",
             "fuzzy"),
            (632, None, "Yersinia pestis", None, "unmapped"),
            (29459, 29459, "Brucella melitensis", "Brucella melitensis",
             "exact")):
        collection.mappings[taxid] = TaxidMapping(
            ncbi_taxid=taxid, canonical_name=name, db_taxid=db_taxid,
            db_name=db_name, confidence=MappingConfidence(confidence),
            match_score=1.0)
    return collection


@contextlib.contextmanager
def _prep_installation(root: Path, *, database: bool = True
                       ) -> Iterator[Dict[str, Any]]:
    """A configuration over a temporary installation whose database has a
    taxonomy index; the taxid mapping collection and the tool lookup are
    fixed while it is held."""
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.core.taxonomy.live_mappings import database_hash
    from nanometa_live.viewmodels import preparation as vp

    folder = Path(tempfile.mkdtemp(prefix="prep-", dir=root))
    project, data = folder / "project", folder / "data"
    db = folder / "databases" / "k2_bioshield"
    for path in (project, data, db):
        path.mkdir(parents=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"fixture " + name.encode())
    mappings = project / ".nanometa" / "mappings"
    mappings.mkdir(parents=True)
    (mappings / f"{database_hash(str(db))}_index.json").write_text("{}")
    saved_env = {k: os.environ.get(k)
                 for k in ("NANOMETA_DATA_DIR", "NANOMETA_PROJECT_DIR")}
    saved = taxid_mapping._mapping_collection
    os.environ["NANOMETA_DATA_DIR"] = str(data)
    os.environ["NANOMETA_PROJECT_DIR"] = str(project)
    taxid_mapping._mapping_collection = _prep_mappings() if database else None
    try:
        with patch.object(vp.shutil, "which",
                          lambda tool: None if tool == "kraken2-inspect"
                          else f"/usr/bin/{tool}"):
            yield {"project_dir": str(project), "data_dir": str(data),
                   "kraken_db": str(db) if database else "",
                   "genome_cache_dir": str(data), "offline_mode": False}
    finally:
        taxid_mapping._mapping_collection = saved
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def preparation_fixtures(root: Path) -> Dict[str, dict]:
    """``GET /preparation``: a prepared installation with a download that
    failed for one organism, a preparation running during an analysis,
    offline mode, an installation with nothing configured, and the error
    state."""
    from nanometa_live.api.models.preparation import PreparationResponse
    from nanometa_live.core.workflow import preparation_records as rec
    from nanometa_live.core.workflow.preparation_state import preparation_lock
    from nanometa_live.viewmodels import preparation as vp
    from nanometa_live.viewmodels.preparation_texts import READ_FAILED

    def body(config, status=None, entries=_PREP_ENTRIES, genomes=None,
             **query):
        view = vp.gather_preparation(
            config=config, status=status or {}, entries=entries,
            genome_manager=genomes if genomes is not None else _PrepGenomes(),
            **query)
        assert view.state == "ok", view.message
        return PreparationResponse.from_view(view).model_dump(mode="json")

    out: Dict[str, dict] = {}
    with _prep_installation(root) as config:
        state = Path(config["project_dir"]) / ".nanometa"
        _prep_records(state, [
            rec.database_verified(), rec.index_built(),
            rec.mappings_generated(4),
            rec.genomes_with_failures(1, 1, ["Yersinia pestis"]),
            rec.blast_record(1, 0, [])])
        out["preparation.default"] = body(config)
        with preparation_lock(Path(config["data_dir"]), "v2", "Run All"):
            out["preparation.running"] = body(
                config, status={"running": True}, show="present")
    with _prep_installation(root) as config:
        state = Path(config["project_dir"]) / ".nanometa"
        _prep_records(state, [rec.genomes_offline(
            1, ["Francisella tularensis", "Yersinia pestis"])])
        out["preparation.offline"] = body(
            dict(config, offline_mode=True),
            genomes=_PrepGenomes(present=((4_005_020, True), (29459, True))))
    with _prep_installation(root, database=False) as config:
        out["preparation.empty"] = body(
            config, entries=[dict(e, enabled=False) for e in _PREP_ENTRIES],
            genomes=_PrepGenomes(present=()))
    out["preparation.error"] = PreparationResponse.from_view(
        vp.error_preparation_view(READ_FAILED.format(kind="OSError"))
    ).model_dump(mode="json")
    return out


def _preparation_job_views() -> Dict[str, Any]:
    """The preparation jobs of ``GET /jobs``: Run All running, done, done
    with warnings and cancelled; a stage failed; a stage refused by a
    preparation Dash runs; a genome download done and failed; an import
    with files waiting for a taxid, and one cancelled."""
    from nanometa_live.api import preparation_jobs as pj
    from nanometa_live.api import preparation_words as pw
    from nanometa_live.core.workflow import preparation_records as rec
    from nanometa_live.core.workflow.preparation_state import busy_sentence

    def outcome(stage, ran, cancel=False):
        try:
            return pj._run_outcome(stage, ran, cancel)
        except (pj.JobCancelled, pj.JobFailed) as ended:
            return ended.sentence

    fine = [rec.database_verified(), rec.index_built(),
            rec.mappings_generated(129)]
    warned = fine + [rec.genomes_with_failures(120, 7, ["Yersinia pestis"])]
    cancelled = fine + [rec.genomes_cancelled(12, 7, [], 110)]
    failed = [rec.failed(rec.PrepStage.VERIFY_DB,
                         rec.database_incomplete_sentence(["hash.k2d"]))]
    yersinia = "Yersinia pestis"
    return {
        "preparation_running": _job(
            pj.KIND_PREPARATION, "running", cancellable=True,
            progress="Downloading reference genomes (4/8): (12/110) "
                     "Brucella melitensis"),
        "preparation_done": _job(pj.KIND_PREPARATION, "done", cancellable=True,
                                 outcome=outcome("all", fine)),
        "preparation_done_with_warnings": _job(
            pj.KIND_PREPARATION, "done", cancellable=True,
            outcome=outcome("all", warned)),
        "preparation_cancelled": _job(
            pj.KIND_PREPARATION, "cancelled", cancellable=True,
            outcome=outcome("all", cancelled, True)),
        "preparation_stage_failed": _job(
            pj.KIND_PREPARATION, "failed", cancellable=True,
            outcome=outcome("verify_db", failed)),
        "preparation_busy": _job(
            pj.KIND_PREPARATION, "failed", cancellable=True,
            outcome=busy_sentence("dash", "Scan Database")),
        "genome_download_done": _job(
            pj.KIND_DOWNLOAD, "done", cancellable=True,
            outcome=pw.FETCHED_AND_BUILT.format(name=yersinia)),
        "genome_download_failed": _job(
            pj.KIND_DOWNLOAD, "failed", cancellable=True,
            outcome=pw.NOT_FETCHED.format(name=yersinia)),
        "genome_import_done": _job(
            pj.KIND_IMPORT, "done", cancellable=True,
            outcome=pw.import_outcome(3, ["mystery.fna", "other.fa"],
                                      "archive")),
        "genome_import_cancelled": _job(
            pj.KIND_IMPORT, "cancelled", cancellable=True,
            outcome=pw.import_cancelled(4)),
    }


def preparation_write_fixtures() -> Dict[str, dict]:
    """The Preparation write routes' answers: one refusal per code, a job
    started of each kind, the sentences of the routes that need no job, and
    the files waiting for a taxid."""
    from nanometa_live.api import preparation_jobs as pj
    from nanometa_live.api import preparation_words as pw
    from nanometa_live.api.models.preparation import (
        PrepChanged, PrepJobStarted, PrepUnrecognisedFile,
        PrepUnrecognisedResponse)
    from nanometa_live.core.taxonomy.profile_override import (
        NO_DATABASE_SENTENCE)
    from nanometa_live.core.workflow.preparation_state import busy_sentence
    from nanometa_live.viewmodels.preparation_texts import (
        DELETE_DURING_RUN, delete_all_sentence)

    out: Dict[str, dict] = {}
    for kind in (pj.KIND_PREPARATION, pj.KIND_DOWNLOAD, pj.KIND_IMPORT):
        out[f"preparation_job_started.{kind}"] = PrepJobStarted(
            job=_job(kind, "queued", cancellable=True)).model_dump(mode="json")
    details = {
        "busy": busy_sentence("dash", "Scan Database"),
        "offline": pw.OFFLINE_DOWNLOAD,
        "running": DELETE_DURING_RUN,
        "count_changed": pw.COUNT_CHANGED.format(
            sentence=delete_all_sentence(68, 3)),
        "invalid": pw.ARCHIVE_NOT_ACCEPTED,
        "unknown_genome": pw.unknown_genome(4005020, deleting=True),
        "not_saved": pw.UNEXPECTED.format(kind="PermissionError"),
    }
    for code, detail in details.items():
        out[f"preparation_refusal.{code}"] = pj.refused(code, detail)[1] \
            .model_dump(mode="json")
    out["preparation_refusal.no_database"] = pj.refused(
        "invalid", NO_DATABASE_SENTENCE)[1].model_dump(mode="json")
    sentences = {
        "deleted_one": pw.DELETED_ONE.format(name="Yersinia pestis",
                                             taxid=632),
        "deleted_all": pw.deleted_all(68, 68),
        "override_applied": "Override applied: GTDB.",
        "override_cleared": "Override cleared -- detection says: NCBI.",
        "readiness_check": pw.CHECK_STARTED,
    }
    for name, sentence in sentences.items():
        out[f"preparation_changed.{name}"] = PrepChanged(
            sentence=sentence).model_dump(mode="json")
    out["preparation_unrecognised.waiting"] = PrepUnrecognisedResponse(
        source="archive", files=[PrepUnrecognisedFile(name=n)
                                 for n in ("mystery.fna", "other.fa")]
    ).model_dump(mode="json")
    out["preparation_unrecognised.none"] = PrepUnrecognisedResponse(
        source=None, files=[]).model_dump(mode="json")
    return out


#: The build machine every Deployment fixture describes.
DEPLOY_PLATFORM = ("Linux", "x86_64")
#: When the interrupted import of the fixture started.
DEPLOY_STARTED_AT = "2026-12-09T10:15:00+00:00"


@contextlib.contextmanager
def _deploy_machine(root: Path) -> Iterator[Dict[str, Any]]:
    """A configuration over a temporary installation, on a Linux build
    machine where Docker is found and Apptainer is not."""
    from nanometa_live.viewmodels import deployment as vd

    folder = Path(tempfile.mkdtemp(prefix="deploy-", dir=root))
    data, project = folder / "data", folder / "project"
    for path in (data, project):
        path.mkdir(parents=True)
    with patch.object(vd.platform, "system", lambda: DEPLOY_PLATFORM[0]), \
            patch.object(vd.platform, "machine", lambda: DEPLOY_PLATFORM[1]), \
            patch.object(vd.shutil, "which",
                         lambda tool: "/usr/bin/docker" if tool == "docker"
                         else None):
        yield {"data_dir": str(data), "project_dir": str(project),
               "kraken_db": str(folder / "db"), "offline_mode": False}


def deployment_fixtures(root: Path) -> Dict[str, dict]:
    """``GET /deployment``: an idle installation, an export from Dash
    running during an analysis, an import that stopped partway, the import
    refused while an analysis starts in offline mode, and the error state;
    ``GET /deployment/defaults`` and ``GET /deployment/estimate``."""
    from nanometa_live.api.models.deployment import (
        DeploymentDefaultsResponse, DeploymentEstimateResponse,
        DeploymentResponse)
    from nanometa_live.core.workflow.bundle_import_marker import (
        EXPORT_WHAT, MARKER_NAME)
    from nanometa_live.core.workflow.preparation_state import preparation_lock
    from nanometa_live.core.workflow.bundle_manager import human_size
    from nanometa_live.viewmodels import deployment as vd
    from nanometa_live.viewmodels import deployment_texts as dt

    def body(config, status=None):
        view = vd.gather_deployment(config=config, status=status or {})
        assert view.state == "ok", view.message
        return DeploymentResponse.from_view(view).model_dump(mode="json")

    out: Dict[str, dict] = {}
    with _deploy_machine(root) as config:
        out["deployment.default"] = body(config)
        with preparation_lock(Path(config["data_dir"]), "dash", EXPORT_WHAT):
            out["deployment.running"] = body(config, {"running": True})
    with _deploy_machine(root) as config:
        (Path(config["data_dir"]) / MARKER_NAME).write_text(json.dumps({
            "bundle": "mobile_lab_bundle.tar.gz",
            "started_at": DEPLOY_STARTED_AT, "holder": "dash"}))
        out["deployment.interrupted"] = body(config)
    with _deploy_machine(root) as config:
        out["deployment.refused"] = body(
            dict(config, offline_mode=True), {"pipeline_status": "starting"})
    out["deployment.error"] = DeploymentResponse.from_view(
        vd.error_deployment_view(dt.READ_FAILED.format(kind="OSError"))
    ).model_dump(mode="json")
    out["deployment_defaults.default"] = DeploymentDefaultsResponse.from_defaults(
        vd.DeploymentDefaults(folder="/home/operator/Downloads",
                              filename=dt.DEFAULT_BUNDLE_NAME,
                              kraken_db="/data/databases/k2_bioshield")
    ).model_dump(mode="json")
    size = 3 * 1024 ** 3 + 412 * 1024 ** 2
    out["deployment_estimate.default"] = DeploymentEstimateResponse.from_estimate(
        vd.EstimateView(bytes=size, text=dt.ESTIMATE_TEXT.format(
            size=human_size(size)))).model_dump(mode="json")
    out["deployment_estimate.failed"] = DeploymentEstimateResponse.from_estimate(
        vd.EstimateView(bytes=None, text=dt.ESTIMATE_FAILED.format(
            kind="PermissionError"))).model_dump(mode="json")
    return out


#: The paths of this machine the deployment details name.
DEPLOY_BUNDLE = "/home/operator/Downloads/mobile_lab_bundle.tar.gz"
DEPLOY_HOME = "/home/operator/.nanometa/data"


def _deployment_job_views() -> Dict[str, Any]:
    """The deployment jobs of ``GET /jobs`` (no path in any outcome): an
    export checking readiness, waiting for a confirmation, stopped by a
    critical problem or a missing prerequisite, written, written with warnings and cancelled; a verify
    of each outcome; an import copying, done, with items to act on, not
    imported, cancelled and stopped by an analysis."""
    from nanometa_live.core.workflow.bundle_manager import COPY_NOT_CANCELLABLE
    from nanometa_live.viewmodels import deployment_texts as dt

    export, verify, imported = "bundle_export", "bundle_verify", "bundle_import"
    return {
        "bundle_export_checking": _job(
            export, "running", cancellable=True,
            progress=dt.CHECKING_READINESS.format(engine="docker")),
        "bundle_export_to_confirm": _job(
            export, "done", cancellable=True,
            outcome=dt.export_not_started(0, 2)),
        "bundle_export_critical": _job(
            export, "done", cancellable=True,
            outcome=dt.export_not_started(1, 0)),
        "bundle_export_prerequisite": _job(
            export, "done", cancellable=True,
            outcome=dt.EXPORT_PREREQUISITE_MISSING),
        "bundle_export_written": _job(
            export, "done", cancellable=True,
            outcome=dt.export_written(3412.6, "docker", 0)),
        "bundle_export_with_warnings": _job(
            export, "done", cancellable=True,
            outcome=dt.export_written(3412.6, "conda", 2)),
        "bundle_export_cancelled": _job(
            export, "cancelled", cancellable=True,
            outcome=dt.EXPORT_CANCELLED),
        "bundle_verify_safe": _job(
            verify, "done", cancellable=True,
            outcome=dt.verify_outcome({"success": True, "warnings": []})),
        "bundle_verify_warnings": _job(
            verify, "done", cancellable=True,
            outcome=dt.verify_outcome({"success": True, "warnings": ["w"]})),
        "bundle_verify_blocked": _job(
            verify, "done", cancellable=True,
            outcome=dt.verify_outcome({"success": False,
                                       "blockers": ["a", "b"]})),
        "bundle_import_copying": _job(
            imported, "running", progress=COPY_NOT_CANCELLABLE),
        "bundle_import_done": _job(imported, "done",
                                   outcome=dt.import_outcome(True, 0)),
        "bundle_import_to_act_on": _job(imported, "done",
                                        outcome=dt.import_outcome(True, 2)),
        "bundle_import_failed": _job(imported, "failed",
                                     outcome=dt.import_outcome(False, 0)),
        "bundle_import_cancelled": _job(
            imported, "cancelled", cancellable=True,
            outcome=dt.IMPORT_CANCELLED),
        "bundle_import_during_run": _job(
            imported, "failed", cancellable=True,
            outcome=dt.IMPORT_DURING_RUN),
    }


def deployment_write_fixtures() -> Dict[str, dict]:
    """The Deployment write routes' answers: one refusal per code, a job
    started of each kind, and the details of an export waiting for a
    confirmation, an export stopped by a missing prerequisite, a written
    export, verifies that are safe, importable
    with warnings and would not import, and imports that completed, have
    items to act on (a database mismatch) and failed."""
    from nanometa_live.api import deployment_jobs as dj
    from nanometa_live.api.models.deployment import (
        DeploymentDetail, DeploymentJobStarted)
    from nanometa_live.core.workflow.bundle_adoption import IMPORTED_RECORD
    from nanometa_live.core.workflow.bundle_manager import IMPORT_RESTART_NOTE
    from nanometa_live.core.workflow.preparation_state import busy_sentence
    from nanometa_live.viewmodels import deployment_texts as dt

    out: Dict[str, dict] = {}
    for kind in dj.KINDS:
        out[f"deployment_job_started.{kind}"] = DeploymentJobStarted(
            job=_job(kind, "queued", cancellable=True)).model_dump(mode="json")
    details = {
        "busy": busy_sentence("dash", "Run All"),
        "running": dt.IMPORT_DURING_RUN,
        "invalid": dt.NAME_NOT_ACCEPTED,
        "exists": dt.FILE_EXISTS.format(name=dt.DEFAULT_BUNDLE_NAME),
        "space": dt.NO_SPACE_TO_IMPORT.format(size="3.4 GB", need="10.2 GB",
                                              free="1.1 GB"),
        "not_saved": dt.UNEXPECTED.format(kind="PermissionError"),
    }
    for code, detail in details.items():
        out[f"deployment_refusal.{code}"] = dj.refused(code, detail)[1] \
            .model_dump(mode="json")
    empty = {"path": None, "size_text": None, "warnings": [], "blockers": [],
             "action_items": [], "needs_confirmation": [], "notes": [],
             "restart_note": None, "stage_links": [], "refusal": None}
    mismatch = {"kraken_db_unset": True, "db_hash_mismatch": True}
    cases = {
        "export_to_confirm": dict(empty, kind="bundle_export", state="done",
                                  needs_confirmation=[
            {"name": "Conda Cache",
             "message": "No pre-warmed conda environments were found."},
            {"name": "Disk Space", "message": "Less than 20 GB free."}]),
        "export_critical": dict(empty, kind="bundle_export", state="done",
                                blockers=["Kraken2 Database: Not found."]),
        "export_refused": dict(empty, kind="bundle_export", state="done",
                               refusal=dt.DOCKER_DAEMON_DOWN),
        "export_written": dict(empty, kind="bundle_export", state="done",
                               path=DEPLOY_BUNDLE, size_text="3.3 GB",
                               warnings=["[conda pre-warm] Pre-warm did not "
                                         "produce a usable env cache."]),
        "verify_blocked": dict(empty, kind="bundle_verify", state="done",
                               path=DEPLOY_BUNDLE,
                               warnings=["Nextflow is older on this machine."],
                               blockers=["2 files differ from the checksums "
                                         "the bundle recorded."]),
        "import_running": dict(empty, kind="bundle_import", state="running",
                               path=DEPLOY_BUNDLE),
        "import_to_act_on": dict(
            empty, kind="bundle_import", state="done", path=DEPLOY_BUNDLE,
            warnings=[dt.IMPORT_FORCED],
            action_items=dt.import_action_items(mismatch, dt.REGENERATE_IN_V2),
            stage_links=dt.mapping_stage_links(mismatch),
            # No import record on a mismatch (decision 16).
            notes=[{"sentence": "The watchlist of the bundle is used.",
                    "level": "info"}],
            restart_note=IMPORT_RESTART_NOTE.format(
                path=f"{DEPLOY_HOME}/config.yaml")),
        "import_done": dict(
            empty, kind="bundle_import", state="done", path=DEPLOY_BUNDLE,
            notes=[{"sentence": "The watchlist of the bundle is used.",
                    "level": "info"},
                   {"sentence": IMPORTED_RECORD.format(
                       date="2026-12-01 10:15"), "level": "info"}],
            restart_note=IMPORT_RESTART_NOTE.format(
                path=f"{DEPLOY_HOME}/config.yaml")),
        "verify_safe": dict(empty, kind="bundle_verify", state="done",
                            path=DEPLOY_BUNDLE),
        "verify_warnings": dict(empty, kind="bundle_verify", state="done",
                                path=DEPLOY_BUNDLE,
                                warnings=["Nextflow is older on this "
                                          "machine."]),
        "import_failed": dict(empty, kind="bundle_import", state="failed",
                              path=DEPLOY_BUNDLE,
                              warnings=["Bundle was built on Linux/x86_64 "
                                        "but field machine is "
                                        "Darwin/arm64. Pre-warmed conda "
                                        "envs and bundled binaries will "
                                        "likely not work. Plan to rebuild "
                                        "conda envs from environment.yml "
                                        "on the field machine."]),
    }
    for name, body in cases.items():
        out[f"deployment_detail.{name}"] = DeploymentDetail.model_validate(
            body).model_dump(mode="json")
    return out


#: The organism of the on-demand validation fixtures, as the Organisms
#: fixtures count it.
VALIDATED = (263, "Francisella tularensis")


def _validated(method: str, *lines, failed=()):
    """A finished validation of ``VALIDATED``: (sample, method, status,
    reads confirmed, reads checked, mean identity) per result."""
    from nanometa_live.core.workflow.validation_models import (
        FailedPart, ResultLine, ValidationOutcome)
    return ValidationOutcome(*VALIDATED, method,
                             tuple(ResultLine(*line) for line in lines),
                             tuple(FailedPart(*part) for part in failed))


def _on_demand_outcomes() -> Dict[str, Any]:
    """name -> the words of a finished validation: confirmed, a weaker
    result, both methods with a check that failed, and no result."""
    from nanometa_live.viewmodels.on_demand import outcome_words
    deep = ("barcode01", "blast", "confirmed", 1180, 1200, 97.5)
    return {
        "confirmed": outcome_words(_validated("blast", deep), None),
        "partial": outcome_words(_validated(
            "minimap2", ("barcode02", "minimap2", "partial", 25, 40, 91.0)),
            "barcode02"),
        "both_with_a_failed_check": outcome_words(_validated(
            "both", deep,
            ("barcode01", "minimap2", "confirmed", 1150, 1200, 96.4),
            failed=[("barcode02", "minimap2")]), "barcode01"),
        "no_result": outcome_words(_validated("blast"), None),
    }


def _on_demand_job_views() -> Dict[str, Any]:
    """The on-demand validation jobs of ``GET /jobs``: each step, done with
    and without a result, failed and cancelled."""
    from nanometa_live.api.jobs import type_failure_text
    from nanometa_live.api.on_demand_jobs import KIND
    from nanometa_live.core.workflow import on_demand_validator as engine
    from nanometa_live.viewmodels.on_demand import CANCELLED
    said = _on_demand_outcomes()
    name = VALIDATED[1]

    def view(state, **texts):
        return _job(KIND, state, cancellable=True, **texts)
    return {
        "on_demand_fetching": view(
            "running", progress=engine.FETCHING.format(name=name)),
        "on_demand_running": view("running", progress=engine.RUNNING),
        "on_demand_done": view("done", progress=engine.READING,
                               outcome=said["confirmed"].sentence),
        "on_demand_no_result": view("done", progress=engine.READING,
                                    outcome=said["no_result"].sentence),
        "on_demand_failed": view(
            "failed", progress=engine.RUNNING,
            outcome=engine.PIPELINE_FAILED.format(name=name) + engine._SEE_LOG),
        "on_demand_failed_unexpected": view(
            "failed", outcome=type_failure_text(KIND, "RuntimeError")),
        "on_demand_cancelled": view("cancelled", progress=engine.RUNNING,
                                    outcome=CANCELLED.format(name=name)),
    }


def _on_demand_refusals(config: Dict[str, Any], genomes: Path
                        ) -> Dict[str, Any]:
    """code -> a refusal of ``POST /organisms/{taxid}/validate``."""
    from nanometa_live.core.workflow.on_demand_genomes import offline_sentence
    from nanometa_live.core.workflow.validation_lock import VALIDATION_RUNNING
    from nanometa_live.core.workflow.validation_models import ValidationTarget
    from nanometa_live.viewmodels import on_demand as od
    sentences = dict(
        od.SENTENCES, orphan=od.ORPHAN.format(pid=48213),
        busy=VALIDATION_RUNNING.format(organism="Yersinia pestis"),
        invalid=od.not_offered_sentence(config, "barcode02"),
        offline_genome=offline_sentence(
            ValidationTarget(562, "Escherichia coli", "blast"), genomes,
            taxids_are_ncbi=True),
        unexpected=od.UNEXPECTED.format(kind="PermissionError"))
    titles = dict(od.TITLES, unexpected=od.UNEXPECTED_TITLE)
    return {code: od.RunRefusal(code, titles[code], sentence)
            for code, sentence in sentences.items()}


def on_demand_fixtures(root: Path) -> Dict[str, dict]:
    """``GET /validation/on-demand`` (possible, possible with settings changed
    since the run, refused during an analysis and for want of a pipeline
    source, another validation running, and unreadable), and the answers of
    ``POST /organisms/{taxid}/validate`` and
    ``GET /validation/on-demand/jobs/{id}``."""
    from nanometa_live.api.models.on_demand import (
        OnDemandJobStarted, OnDemandRefusal, OnDemandResult, OnDemandView)
    from nanometa_live.api.on_demand_jobs import KIND
    from nanometa_live.core.workflow.validation_lock import validation_lock
    from nanometa_live.viewmodels import on_demand as od

    folder = Path(tempfile.mkdtemp(prefix="on-demand-", dir=root))
    reads = folder / "results" / "kraken2"
    reads.mkdir(parents=True)
    (reads / "barcode01.kraken2.classified.fastq.gz").write_bytes(b"")
    config = {"data_dir": str(folder), "pipeline_source": "remote:dev",
              "results_output_directory": str(folder / "results"),
              "blast_validation": True, "min_reads_for_validation": 10}
    offers = {
        "available": od.gather_on_demand(config, {}),
        "refused": od.gather_on_demand(config, {"running": True}),
        "no_pipeline": od.gather_on_demand(
            dict(config, pipeline_source=""), {}),
        "unreadable": od.unread_offer(OSError()),
    }
    with validation_lock(folder, holder="dash", organism="Yersinia pestis"):
        offers["running"] = od.gather_on_demand(config, {})
    (folder / "results" / ".nanometa.run.json").write_text(json.dumps(
        {"analysis_settings": {"validation_identity_threshold": 80,
                               "minimap2_min_mapq": 10}}), encoding="utf-8")
    offers["settings_changed"] = od.gather_on_demand(config, {})
    out = {f"on_demand.{name}": OnDemandView.from_offer(offer)
           for name, offer in offers.items()}
    for code, refusal in _on_demand_refusals(config, folder).items():
        out[f"on_demand_refusal.{code}"] = OnDemandRefusal.from_refusal(refusal)
    out["on_demand_job_started.default"] = OnDemandJobStarted(
        job=_job(KIND, "queued", cancellable=True))
    for name, said in _on_demand_outcomes().items():
        out[f"on_demand_result.{name}"] = OnDemandResult.from_words(
            VALIDATED[0], said)
    return {name: body.model_dump(mode="json") for name, body in out.items()}


def build_fixtures() -> Dict[str, dict]:
    """Fixture name (``<group>.<name>``) to response body."""
    _ensure_path()
    with _isolated_environment() as root, _loader_caps_kept():
        fixtures: Dict[str, dict] = {}
        fixtures.update(verdict_fixtures(root))
        fixtures.update(alert_fixtures(root))
        fixtures.update(acknowledge_fixtures())
        fixtures.update(run_status_fixtures(root))
        fixtures.update(sample_fixtures())
        fixtures.update(readiness_fixtures(root))
        fixtures.update(organism_fixtures(root))
        fixtures.update(dashboard_fixtures(root))
        fixtures.update(sample_table_fixtures(root))
        fixtures.update(notice_fixtures(root))
        fixtures.update(pathogen_report_fixtures(root))
        fixtures.update(reports_fixtures(root))
        fixtures.update(qc_fixtures(root))
        fixtures.update(qc_samples_fixtures(root))
        fixtures.update(qc_charts_fixtures(root))
        fixtures.update(taxonomy_fixtures(root))
        fixtures.update(validation_fixtures(root))
        fixtures.update(validation_coverage_fixtures(root))
        fixtures.update(run_control_fixtures())
        fixtures.update(job_fixtures())
        fixtures.update(export_fixtures())
        fixtures.update(configuration_fixtures())
        fixtures.update(config_presets_fixtures())
        fixtures.update(watchlist_fixtures(root))
        fixtures.update(watchlist_change_fixtures(root))
        fixtures.update(watchlist_job_fixtures(root))
        fixtures.update(preparation_fixtures(root))
        fixtures.update(preparation_write_fixtures())
        fixtures.update(deployment_fixtures(root))
        fixtures.update(deployment_write_fixtures())
        fixtures.update(on_demand_fixtures(root))
        fixtures.update(rule_fixtures())
    return fixtures


def index_of(names: List[str]) -> Dict[str, List[str]]:
    return {group: sorted(n.split(".", 1)[1] for n in names
                          if n.startswith(group + "."))
            for group in GROUPS}


def render(body: dict) -> str:
    return json.dumps(body, indent=2, sort_keys=True) + "\n"


def expected_files(fixtures: Dict[str, dict]) -> Dict[str, str]:
    """File name to file text, index included."""
    files = {f"{name}.json": render(body) for name, body in fixtures.items()}
    files["index.json"] = render(index_of(list(fixtures)))
    return files


def main(argv: List[str]) -> int:
    files = expected_files(build_fixtures())
    if "--check" in argv:
        present = {p.name: p.read_text() for p in OUTPUT_DIR.glob("*.json")}
        if present != files:
            print("API fixtures differ from what Python builds now. Run: "
                  "python scripts/dump_api_fixtures.py", file=sys.stderr)
            return 1
        return 0
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for stale in OUTPUT_DIR.glob("*.json"):
        if stale.name not in files:
            stale.unlink()
    for name, text in files.items():
        (OUTPUT_DIR / name).write_text(text)
    print(f"Wrote {len(files)} files to {OUTPUT_DIR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
