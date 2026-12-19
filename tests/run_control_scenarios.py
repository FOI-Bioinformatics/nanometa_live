"""Scenarios of the Start decision, for the oracle and the start plan's tests.

Each scenario is a results folder written under a root, a configuration,
a readiness state and a fake backend. ``FakeBackend`` answers through
``BackendManager``'s own static helpers (results found, run record, input
fingerprint, settings difference), so the facts come from the folder on
disk; the transition, the watchlist comparison (which reads the live
watchlist singleton), the orphan check and ``start_async`` are set per
scenario. Nothing is launched.

The oracle of Dash's decisions (``tests/fixtures/run_control_oracle/``) was
recorded over these scenarios before the start plan existed.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from nanometa_live.core.workflow.backend_manager import BackendManager

ROOT_TOKEN = "<root>"

# A computed readiness state with nothing failing.
READY = {
    "ready": True,
    "summary": {"total": 1, "passed": 1, "failed": 0,
                "critical_failures": 0, "warnings": 0},
    "checks": [{"name": "Kraken2 Database", "passed": True,
                "severity": "critical", "message": "Database found"}],
    "computed_at": 1.0,
    "error": None,
}

# Two critical failures and a warning; the warning does not block.
FAILING = {
    "ready": False,
    "summary": {"total": 3, "passed": 0, "failed": 3,
                "critical_failures": 2, "warnings": 1},
    "checks": [
        {"name": "Kraken2 Database", "passed": False, "severity": "critical",
         "message": "Database not found at /db/k2"},
        {"name": "Input Directory", "passed": False, "severity": "critical",
         "message": "Input directory does not exist"},
        {"name": "Disk Space", "passed": False, "severity": "warning",
         "message": "8 GB free"},
    ],
    "computed_at": 1.0,
    "error": None,
}

# A check that raised: no rows, an error.
ERRORED = {
    "ready": False,
    "summary": {"total": 0, "passed": 0, "failed": 0,
                "critical_failures": 0, "warnings": 0},
    "checks": [],
    "computed_at": 1.0,
    "error": "probe crashed",
}

BASE_CONFIG: Dict[str, Any] = {
    "analysis_name": "R1",
    "nanopore_output_directory": "/data/in",
    "sample_handling": "by_barcode",
    "processing_mode": "batch",
    "kraken_db": "/db/k2",
    "kraken2_confidence": 0.05,
    "kraken2_minimum_hit_groups": 2,
    "qc_tool": "chopper",
    "chopper_minlength": 1000,
    "chopper_maxlength": None,
    "chopper_quality": 10,
    "filtlong_min_length": 1000,
    "validation_identity_threshold": 90,
    "e_val_cutoff": 0.01,
    "minimap2_min_mapq": 20,
    "validation_method": "blast",
}

# Eight settings changed between the recorded run and the current
# configuration: more than the six rows the dialog lists.
EIGHT_CHANGES = {
    "kraken2_confidence": 0.3,
    "kraken2_minimum_hit_groups": 3,
    "qc_tool": "filtlong",
    "chopper_minlength": 500,
    "chopper_maxlength": 50000,
    "chopper_quality": 12,
    "filtlong_min_length": 800,
    "validation_identity_threshold": 85,
}

ORPHAN = {
    "nextflow_pid": 4242, "nextflow_started_at": "2026-11-30T10:00:00",
    "acquired_at": "2026-11-30T09:59:58", "user": "operator",
    "hostname": "field-laptop", "pid": 1234,
}


class FakeBackend:
    """The backend surface the Start decisions read; launches nothing."""

    detect_existing_results = staticmethod(BackendManager.detect_existing_results)
    read_run_metadata = staticmethod(BackendManager.read_run_metadata)
    fingerprint_matches = staticmethod(BackendManager.fingerprint_matches)
    analysis_settings_diff = staticmethod(BackendManager.analysis_settings_diff)
    _orphan_message = staticmethod(BackendManager._orphan_message)

    def __init__(self, *, transition: bool = False,
                 start_result: Tuple[bool, str, Optional[int]] = (
                     True, "Start running in the background...", 1),
                 watchlist_match: Optional[bool] = None,
                 orphan: Optional[Dict[str, Any]] = None):
        self._transition = transition
        self._start_result = start_result
        self._watchlist_match = watchlist_match
        self._orphan = orphan
        self.start_calls: List[Dict[str, Any]] = []
        self.config: Optional[Dict[str, Any]] = None

    def transition_in_progress(self) -> bool:
        return self._transition

    def watchlist_matches(self, outdir: str) -> Optional[bool]:
        return self._watchlist_match

    def read_orphan_run(self, outdir: Optional[str]) -> Optional[Dict[str, Any]]:
        if self._orphan is None or not outdir:
            return None
        return dict(self._orphan, results_dir=outdir,
                    lock_file=os.path.join(outdir, ".nanometa.lock"))

    def start_async(self, profile=None, resume=False, archive_outdir=None,
                    config=None):
        self.start_calls.append({"profile": profile, "resume": resume,
                                 "archive_outdir": archive_outdir})
        # As BackendManager.start_async: the configuration is taken only
        # when the start is accepted, and the outcome says whether it was.
        if config is not None and self._start_result[0]:
            self.config = dict(config)
            self._taken = self._start_result[2]
        return self._start_result

    def transition_outcome(self, transition_id):
        if transition_id is not None and transition_id == getattr(self, "_taken", None):
            return {"config_taken": True}
        return None


class HeldReadiness:
    """A readiness service holding one result, checked for one configuration.

    ``latest()`` is what Dash's Start gate and the API read; ``submit`` is
    recorded (a plan refused for readiness asks for a check).
    """

    def __init__(self, state, config, entries=(), submitted=None):
        from nanometa_live.viewmodels.readiness import (
            ReadinessSnapshot, not_checked_snapshot, readiness_fingerprint)
        # The input the service is checking: ``submitted`` (the held
        # configuration by default), first submitted just now.
        self.input = readiness_fingerprint(
            submitted if submitted is not None else config, list(entries))
        if state is None:
            self.snapshot = not_checked_snapshot()
        else:
            self.snapshot = ReadinessSnapshot(
                state=state, ts=1.0, checked=True,
                fingerprint=readiness_fingerprint(config, list(entries)))
        self.submitted: List[Tuple[Any, Any]] = []

    def latest(self):
        return self.snapshot

    def current_input(self):
        return self.input

    def submitted_age(self, fingerprint):
        return 0.0 if fingerprint == self.input else None

    def submit(self, config, watchlist_entries=None, **_kwargs):
        self.submitted.append((config, watchlist_entries))


def plan_facts(backend, *, found=(), record=True, running=False):
    """Set the facts the start plan reads on a MagicMock backend: no
    transition, no orphan pipeline, ``found`` result subfolders, a run
    record (``record``) with no recorded input, watchlist or settings to
    compare, and a backend status running or not (``plan_stop``)."""
    backend.transition_in_progress.return_value = False
    backend.read_orphan_run.return_value = None
    backend.detect_existing_results.return_value = list(found)
    backend.read_run_metadata.return_value = {"written_at": "t"} if record else None
    backend.fingerprint_matches.return_value = None
    backend.watchlist_matches.return_value = None
    backend.analysis_settings_diff.return_value = None
    backend.get_status.return_value = {"running": running}
    return backend


@contextmanager
def process_readiness(state, config, entries=(), submitted=None):
    """The process's readiness service holds ``state`` checked for ``config``,
    and the enabled watchlist reads as ``entries``; it is checking
    ``submitted`` (``config`` by default). Dash's Start reads the service
    (Correction R6), not a tab's readiness-state copy."""
    from nanometa_live.viewmodels import readiness as readiness_module
    held = HeldReadiness(state, config, entries, submitted)
    with patch.object(readiness_module, "_service", held), \
            patch("nanometa_live.viewmodels.run_control."
                  "watchlist_entries_snapshot", lambda config: list(entries)):
        yield held


def write_folder(root: str, name: str, *, results: bool = True,
                 record_config: Optional[Dict[str, Any]] = None,
                 record_settings: bool = True) -> str:
    """A results folder ``<root>/<name>``; returns its path.

    ``results`` writes files into ``kraken2/`` and ``fastp/``.
    ``record_config`` writes ``.nanometa.run.json`` as a run with that
    configuration would have (its input fingerprint and, with
    ``record_settings``, its analysis settings).
    """
    outdir = os.path.join(root, name)
    os.makedirs(outdir, exist_ok=True)
    if results:
        for sub, fname in (("kraken2", "s1.kraken2.report.txt"),
                           ("fastp", "s1.fastp.json")):
            os.makedirs(os.path.join(outdir, sub), exist_ok=True)
            with open(os.path.join(outdir, sub, fname), "w") as fh:
                fh.write("x\n")
    if record_config is not None:
        record = {
            "fingerprint": BackendManager.compute_input_fingerprint(record_config),
            "watchlist_fingerprint": "",
            "written_at": "2026-11-30T09:00:00",
        }
        if record_settings:
            record["analysis_settings"] = BackendManager._analysis_settings(
                record_config)
        with open(os.path.join(outdir, BackendManager.RUN_METADATA_FILENAME),
                  "w") as fh:
            json.dump(record, fh)
    return outdir


def config_for(outdir: str, **overrides) -> Dict[str, Any]:
    """The base configuration writing to ``outdir`` (the override)."""
    config = dict(BASE_CONFIG, results_dir_override=outdir)
    config.update(overrides)
    return config


# ---------------------------------------------------------------------------
# The first Start (Dash: start_or_prompt_stop)
# ---------------------------------------------------------------------------

START_CASES = (
    "no_config", "not_checked", "not_ready", "readiness_error",
    "visualization_only", "in_progress", "launch", "launch_refused",
    "collision_no_record", "collision_same_input", "collision_input_differs",
    "collision_watchlist_differs", "collision_settings_differ",
    "collision_many_settings", "collision_realtime",
    "collision_no_settings_recorded",
)


def start_case(name: str, root: str):
    """``(config, readiness_state, backend)`` of a first-Start scenario.

    ``readiness_state`` is the readiness-state Store value; None is a
    result never computed.
    """
    clean = os.path.join(root, name)
    if name == "no_config":
        return None, READY, FakeBackend()
    if name == "not_checked":
        return config_for(clean), None, FakeBackend()
    if name == "not_ready":
        return config_for(clean), FAILING, FakeBackend()
    if name == "readiness_error":
        return config_for(clean), ERRORED, FakeBackend()
    if name == "visualization_only":
        return config_for(clean, visualization_only=True), READY, FakeBackend()
    if name == "in_progress":
        return config_for(clean), READY, FakeBackend(transition=True)
    if name == "launch":
        return config_for(clean), READY, FakeBackend()
    if name == "launch_refused":
        return config_for(clean), READY, FakeBackend(
            start_result=(False, "Backend is already running", None))
    return _collision_case(name, root)


def _collision_case(name: str, root: str):
    if name == "collision_no_record":
        outdir = write_folder(root, name)
        return config_for(outdir), READY, FakeBackend()
    if name == "collision_same_input":
        outdir = write_folder(root, name, record_config=config_for("x"))
        return config_for(outdir), READY, FakeBackend(watchlist_match=True)
    if name == "collision_input_differs":
        outdir = write_folder(root, name, record_config=config_for(
            "x", nanopore_output_directory="/data/other"))
        return config_for(outdir), READY, FakeBackend(watchlist_match=True)
    if name == "collision_watchlist_differs":
        outdir = write_folder(root, name, record_config=config_for("x"))
        return config_for(outdir), READY, FakeBackend(watchlist_match=False)
    if name == "collision_settings_differ":
        outdir = write_folder(root, name, record_config=config_for("x"))
        return (config_for(outdir, kraken2_confidence=0.3, chopper_maxlength=""),
                READY, FakeBackend(watchlist_match=True))
    if name == "collision_many_settings":
        outdir = write_folder(root, name, record_config=config_for("x"))
        return (config_for(outdir, **EIGHT_CHANGES), READY,
                FakeBackend(watchlist_match=False))
    if name == "collision_realtime":
        outdir = write_folder(root, name, record_config=config_for(
            "x", processing_mode="realtime"))
        return (config_for(outdir, processing_mode="realtime"), READY,
                FakeBackend(watchlist_match=None))
    if name == "collision_no_settings_recorded":
        outdir = write_folder(root, name, record_config=config_for("x"),
                              record_settings=False)
        return (config_for(outdir, kraken2_confidence=0.3), READY,
                FakeBackend(watchlist_match=None))
    raise KeyError(name)


# ---------------------------------------------------------------------------
# The collision dialog's decision (Dash: handle_collision_choice)
# ---------------------------------------------------------------------------

DECISION_CASES = (
    "cancel", "in_progress", "no_config", "no_folder",
    "resume_without_record", "archive", "continue", "launch_refused",
    "continue_input_differs", "continue_record_gone",
)

# The button each decision case presses.
DECISION_BUTTON = {
    "cancel": "collision-cancel-btn",
    "archive": "collision-archive-btn",
    "launch_refused": "collision-archive-btn",
    "no_config": "collision-archive-btn",
    "no_folder": "collision-archive-btn",
    "in_progress": "collision-archive-btn",
}


def decision_button(name: str) -> str:
    return DECISION_BUTTON.get(name, "collision-resume-btn")


def pending_for(backend: FakeBackend, outdir: str,
                config: Dict[str, Any]) -> Dict[str, Any]:
    """The pending Store value Dash's first Start writes for ``outdir``."""
    return {
        "outdir": outdir,
        "found": backend.detect_existing_results(outdir),
        "input_match": backend.fingerprint_matches(outdir, config),
        "watchlist_match": backend.watchlist_matches(outdir),
        "has_metadata": backend.read_run_metadata(outdir) is not None,
    }


def decision_case(name: str, root: str):
    """``(config, pending, backend)`` of a decision scenario.

    ``no_folder`` is the case where the folder cannot be resolved; the
    caller patches ``resolve_run_outdir`` to return "" for it.
    """
    if name == "no_folder":
        config = dict(BASE_CONFIG)
        return config, {"outdir": "", "found": ["kraken2"],
                        "has_metadata": True}, FakeBackend()
    if name == "resume_without_record":
        outdir = write_folder(root, name)
        backend = FakeBackend()
    elif name == "continue_input_differs":
        outdir = write_folder(root, name, record_config=config_for(
            "x", nanopore_output_directory="/data/other"))
        backend = FakeBackend(watchlist_match=True)
    else:
        outdir = write_folder(root, name, record_config=config_for("x"))
        backend = FakeBackend(
            watchlist_match=True,
            transition=(name == "in_progress"),
            start_result=((False, "Backend is already running", None)
                          if name == "launch_refused"
                          else (True, "Start running in the background...", 1)))
    config = config_for(outdir)
    pending = pending_for(backend, outdir, config)
    if name == "no_config":
        config = None
    if name == "continue_record_gone":
        # The dialog was shown with a run record; it is gone at the decision.
        os.remove(os.path.join(outdir, BackendManager.RUN_METADATA_FILENAME))
    return config, pending, backend


# ---------------------------------------------------------------------------
# The collision body (Dash: render_collision_body), every section combination
# ---------------------------------------------------------------------------

TWO_CHANGES = [("Kraken2 confidence", 0.05, 0.3),
               ("Maximum read length", None, "")]
EIGHT_ROWS = [
    ("Kraken2 confidence", 0.05, 0.3),
    ("Kraken2 minimum hit groups", 2, 3),
    ("QC tool", "chopper", "filtlong"),
    ("Minimum read length", 1000, 500),
    ("Maximum read length", None, 50000),
    ("Minimum read quality", 10, 12),
    ("Filtlong minimum length", 1000, 800),
    ("Validation identity", 90, 85),
]
SETTINGS_DIFFS = {"none": None, "empty": [], "two": TWO_CHANGES,
                  "eight": EIGHT_ROWS}


def body_cases():
    """``(case name, kwargs of render_collision_body)`` for each combination."""
    out = []
    for has_metadata in (True, False):
        for input_match in (None, True, False):
            for watchlist_match in (None, True, False):
                for diff_name, diff in SETTINGS_DIFFS.items():
                    for realtime in (False, True):
                        name = (f"meta={has_metadata}|input={input_match}|"
                                f"watchlist={watchlist_match}|settings={diff_name}|"
                                f"realtime={realtime}")
                        out.append((name, {
                            "outdir": "/results/R1",
                            "found": ["kraken2", "fastp", "validation"],
                            "input_match": input_match,
                            "has_metadata": has_metadata,
                            "watchlist_match": watchlist_match,
                            "realtime": realtime,
                            "settings_diff": diff,
                        }))
    out.append(("nothing_found", {"outdir": "/results/R1", "found": []}))
    return out
