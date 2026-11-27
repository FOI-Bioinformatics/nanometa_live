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

Run it after changing a response model, a view model or a state's wording,
review the difference and commit the files with the change;
tests/test_api_fixtures.py fails while the two disagree.
"""

import contextlib
import dataclasses
import json
import logging
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "tests" / "fixtures" / "api"

EPOCH = 7
RESULTS_DIR = "/results/demo"
#: Seconds since the epoch written into every computed readiness state.
READINESS_COMPUTED_AT = 1790000000.0
GROUPS = ("verdict", "alerts", "run_status", "samples", "readiness")

#: A configuration with a watchlist loaded and the run's own read floor.
CONFIG: Dict[str, Any] = {"analysis_name": "demo",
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


def verdict_response(result) -> Dict[str, Any]:
    from nanometa_live.api.models import VerdictResponse, VerdictView
    return VerdictResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        verdict=VerdictView.from_result(result)).model_dump(mode="json")


def verdict_fixtures(root: Path) -> Dict[str, dict]:
    return {f"verdict.{name}": verdict_response(gather(case, root)[0])
            for name, case in verdict_cases().items()}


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


def alerts_response(panel) -> Dict[str, Any]:
    from nanometa_live.api.models import AlertPanelView, AlertsResponse
    return AlertsResponse(
        epoch=EPOCH, results_dir=RESULTS_DIR,
        panel=AlertPanelView.from_panel(panel)).model_dump(mode="json")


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
    return out


# --------------------------------------------------------------------------- #
# Run status
# --------------------------------------------------------------------------- #

STARTED_AT = "2026-11-27T09:00:00"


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


def run_status_response(status: Dict[str, Any],
                        config: Dict[str, Any]) -> Dict[str, Any]:
    from nanometa_live.api.app import _lenient_run_status
    from nanometa_live.api.models import HeaderStatusView, RunStatusResponse
    from nanometa_live.viewmodels.run import header_status, resolve_run_state
    return RunStatusResponse(
        epoch=EPOCH, run=resolve_run_state(config, status),
        header=HeaderStatusView.from_status(header_status(
            status, config, include_last_update=False)),
        status=_lenient_run_status(status)).model_dump(mode="json")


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
    return {f"run_status.{name}": run_status_response(status, config)
            for name, (status, config) in cases.items()}


# --------------------------------------------------------------------------- #
# Samples
# --------------------------------------------------------------------------- #

def samples_response(infos) -> Dict[str, Any]:
    from nanometa_live.api.models import SamplesResponse, SampleView
    return SamplesResponse(
        epoch=EPOCH,
        samples=[SampleView(**dataclasses.asdict(i)) for i in infos],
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
        {"results_output_directory": str(out_dir)})
    output_missing = checker._check_output_directory(
        {"results_output_directory": f"{MISSING}/results_demo"})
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
# Build
# --------------------------------------------------------------------------- #

@contextlib.contextmanager
def _isolated_environment() -> Iterator[Path]:
    """A temporary folder, with the operator's Start override unset."""
    saved = os.environ.pop("NANOMETA_ALLOW_NOT_READY", None)
    try:
        with tempfile.TemporaryDirectory(prefix="nm-fixtures-") as tmp:
            yield Path(tmp)
    finally:
        if saved is not None:
            os.environ["NANOMETA_ALLOW_NOT_READY"] = saved


def build_fixtures() -> Dict[str, dict]:
    """Fixture name (``<group>.<name>``) to response body."""
    _ensure_path()
    with _isolated_environment() as root:
        fixtures: Dict[str, dict] = {}
        fixtures.update(verdict_fixtures(root))
        fixtures.update(alert_fixtures(root))
        fixtures.update(run_status_fixtures(root))
        fixtures.update(sample_fixtures())
        fixtures.update(readiness_fixtures(root))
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
