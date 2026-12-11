"""The start plan: what a Start does, decided once for Dash and the API.

``plan_start`` answers one of three things for a press of Start, or for a
decision in the collision dialog:

- ``refuse``, with a ``RefusalView`` (title, sentence, code);
- ``collision``, with a ``CollisionView`` describing the results already in
  the run's folder;
- ``launch``, with the configuration to launch (its
  ``results_output_directory`` derived), and whether to archive or resume.

It reads the filesystem only through the backend's static helpers (results
found, run record, input fingerprint, settings difference, watchlist
comparison, orphan check) and asks the backend whether a transition is in
progress; it starts, archives and submits nothing. The checks run in this
order, on the first press and again on every decision:

1. the decision is understood (``decision`` in archive/continue/None, the
   folder and the key text or None);
2. a configuration is loaded;
3. not visualization-only mode (Correction R3);
4. no start or stop transition is in progress, and no run is active. This
   comes before readiness: a launch writes the derived folder into the
   configuration, which moves its readiness fingerprint, and a second press
   during or after a launch is told a start is in progress. Nor does a
   bundle import hold the preparation lock of the installation the
   configuration names (``import_running``, plan 4f): a run started during
   the copy would read genomes, the conda cache and a configuration being
   replaced. Nor does an on-demand validation run in that installation
   (``running_validation``, plan 4g), or only its Nextflow: it uses the
   launch folder and the work folder a run would;
5. readiness: the readiness service's snapshot must describe this
   configuration (Correction R6) and have no failing critical check;
6. the run's folder can be determined (``resolve_run_outdir``);
7. no pipeline of an earlier session writes the folder (``read_orphan_run``);
8. a decision acts only on the description it showed (ruling 3): for
   another folder it is a new collision when results are found there, else
   refused (``not_understood``); in the same folder, a key that is missing
   or differs from ``CollisionView.key`` gives a new collision; a folder
   emptied since the dialog launches a fresh run there;
9. existing results: without a decision a collision; with a decision for
   the description shown, Archive launches with the archive, and Continue
   launches with resume only when the run record is on disk (Correction R2)
   and records the same input (Correction R10).

Readiness contract: ``plan_start`` and ``run_controls`` read the snapshot
they are given and never submit. When a plan is refused with a code in
``READINESS_REFUSAL_CODES``, the caller submits the configuration it passed
to the readiness service with the same entries
(``get_readiness_service().submit(config, entries)``); the service checks it
when its probe window for that configuration has lapsed, so a submit after a
fresh failing result costs nothing.

The module imports neither pydantic nor fastapi, nor Dash at import time.
``plan_start`` and ``run_controls`` import ``app/utils/start_gate.py`` and
``app/utils/outdir_resolution.py`` when called, and importing a module of
the ``nanometa_live.app`` package imports Dash (the package's
``__init__``), so a call does.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, replace
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot
from nanometa_live.core.workflow.bundle_import_marker import import_running
from nanometa_live.core.workflow.validation_lock import (
    running_sentence,
    running_validation,
)
from nanometa_live.viewmodels.readiness import (
    ReadinessSnapshot,
    readiness_fingerprint,
)

START_LABEL = "Start Analysis"
STOP_LABEL = "Stop Analysis"

REFUSAL_CODES = (
    "no_config", "not_ready", "readiness_other_config", "visualization_only",
    "in_progress", "orphan", "no_folder", "resume_without_record",
    "input_differs", "not_running", "not_understood", "import_running",
    "validation_running",
)

# The refusals after which the caller submits the configuration to the
# readiness service (see the module docstring).
READINESS_REFUSAL_CODES = ("not_ready", "readiness_other_config")

DECISIONS = ("archive", "continue")

# ---------------------------------------------------------------------------
# Refusal words
# ---------------------------------------------------------------------------

NO_CONFIG_TITLE = "Error"
NO_CONFIG_AT_START = (
    "No configuration loaded. Please load or configure settings first.")
NO_CONFIG_AT_DECISION = "No configuration loaded."
NOT_READY_TITLE = "Not ready to start"
READINESS_OTHER_CONFIG_TITLE = "Readiness is being checked"
READINESS_OTHER_CONFIG = (
    "The last readiness check describes a different configuration. This "
    "configuration is being checked now; start again when the check has "
    "finished.")
VISUALIZATION_ONLY_TITLE = "Not available"
VISUALIZATION_ONLY = (
    "Not available in visualization mode - displaying existing results only")
IN_PROGRESS_AT_START_TITLE = "Please wait"
IN_PROGRESS_AT_DECISION_TITLE = "Already in progress"
IN_PROGRESS = "A start or stop is already in progress."
RUNNING_TITLE = "Analysis running"
RUNNING = "An analysis is already running."
IMPORT_RUNNING_TITLE = "Bundle import running"
IMPORT_RUNNING = "A bundle import is running; start the analysis after it ends."
VALIDATION_RUNNING_TITLE = "On-demand validation running"
ORPHAN_TITLE = "A pipeline from an earlier session is still running"
NO_FOLDER_TITLE = "Results folder unknown"
NO_FOLDER = (
    "Could not determine the results folder for this run. Set the Run name "
    "or the Results folder in the Configuration tab and try again.")
RESUME_NOT_ALLOWED_TITLE = "Resume not allowed"
RESUME_WITHOUT_RECORD = (
    "This folder has no Nanometa Live run record, so resuming could clobber "
    "unrelated data. Choose 'Move existing & start fresh' or cancel.")
INPUT_DIFFERS = (
    "Continuing would mix results from two different inputs. Move the "
    "existing results to a subfolder, or choose another results folder.")
NOT_RUNNING_TITLE = "Nothing to stop"
NOT_RUNNING = "No analysis is running."
NOT_UNDERSTOOD_TITLE = "Not understood"
NOT_UNDERSTOOD = "The decision was not understood; open the dialog again."

# ---------------------------------------------------------------------------
# Collision dialog words (Dash: app/components/collision_modal.py)
# ---------------------------------------------------------------------------

NO_RECORD_HEADING = "This folder contains data not created by Nanometa Live."
NO_RECORD_SENTENCE = (
    "There is no run record (.nanometa.run.json) here, so its contents are "
    "unknown. Move the existing data to a subfolder to continue, or cancel "
    "and choose a different output directory. Resuming is disabled to avoid "
    "clobbering it.")
INPUT_DIFFERS_HEADING = "Input differs from the previous run."
INPUT_DIFFERS_SENTENCE = (
    "Resuming would mix results from two unrelated datasets. Move the "
    "existing results to a subfolder, or cancel and choose a different "
    "output directory.")
WATCHLIST_DIFFERS_HEADING = "Different watchlist than the previous run."
WATCHLIST_DIFFERS_SENTENCE = (
    "The existing results were screened against a different organism set, "
    "so verdicts rendered from mixed results will not be comparable. Archive "
    "first for a clean screen, or continue knowingly.")
SETTINGS_DIFFER_HEADING = "Analysis settings differ from the previous run."
SETTINGS_DIFFER_SENTENCE = (
    "Continuing adds batches classified under these settings to results "
    "produced under the previous ones, and the combined report does not "
    "record which is which. Archive first for a clean run, or continue "
    "knowingly.")

# Dash draws these two tokens of the option texts as code.
ARCHIVE_FOLDER = "_archive_<time>/"
RESUME_FLAG = "-resume"
ARCHIVE_TEXT = (
    "Renames the subdirectories above into a timestamped " + ARCHIVE_FOLDER
    + " subfolder so the new run starts clean. (Recommended.)")
CANCEL_TEXT = (
    "Close this dialog so you can change the Nanometa Live Results Folder "
    "(output) in the Configuration tab.")
_RESUME_REALTIME = (
    "In real-time mode the input files the previous run finished classifying "
    "are skipped and its cumulative counts are carried forward; files it "
    "never finished are classified again. Needs a nanometanf that writes "
    "pipeline_info/processed_inputs.tsv (2026-09 or later); an older pipeline "
    "classifies every file again from zero. ")
_RESUME_BATCH = "Nextflow skips steps whose inputs are unchanged. "

SETTINGS_ROWS_SHOWN = 6
NOT_SET = "not set"

# Why a decision is answered with the dialog again (ruling 3 of plan 4a).
COLLISION_CHANGED = ("The results folder changed since this dialog opened; "
                     "review and choose again.")


def resume_text(realtime: bool) -> str:
    """What Continue does, in the run's processing mode."""
    return ("Keeps the existing results and launches with " + RESUME_FLAG
            + ". " + (_RESUME_REALTIME if realtime else _RESUME_BATCH)
            + "Only safe when the new input is the same as the previous run.")


def setting_value_text(value: Any) -> str:
    """A setting's value in a difference row; empty means not set."""
    if value is None or value == "":
        return NOT_SET
    return str(value)


def settings_rows(settings_diff: Optional[Sequence[Tuple[str, Any, Any]]]
                  ) -> Tuple[str, ...]:
    """``"<label>: <prior> \u2192 <current>"`` for the first six differences,
    then ``"...and N more"``."""
    diff = list(settings_diff or ())
    rows = [f"{label}: {setting_value_text(prior)} \u2192 "
            f"{setting_value_text(current)}"
            for label, prior, current in diff[:SETTINGS_ROWS_SHOWN]]
    if len(diff) > SETTINGS_ROWS_SHOWN:
        rows.append(f"...and {len(diff) - SETTINGS_ROWS_SHOWN} more")
    return tuple(rows)


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RefusalView:
    """A Start, decision or Stop that is refused, with its reason.

    ``level`` is the colour of the refusal: danger, warning or info (Dash's
    toast colour where Dash showed one).
    """
    title: str
    message: str
    code: str
    level: str


@dataclass(frozen=True)
class CollisionView:
    """The results already in the run's folder, and the choices offered."""
    outdir: str
    found: Tuple[str, ...]
    has_metadata: bool
    input_match: Optional[bool]
    watchlist_match: Optional[bool]
    settings_rows: Tuple[str, ...]
    sections: Tuple[Tuple[str, str, str], ...]   # (level, heading, sentence)
    resume_text: Optional[str]
    archive_text: str
    cancel_text: str
    can_continue: bool
    # A digest of what the dialog states (folder, subfolders found, run
    # record, input, watchlist, settings rows); a decision carries the key
    # it was shown and is acted on only when the key is still current.
    key: str
    # Set when a decision is answered with this description because the
    # folder or what the dialog stated changed (COLLISION_CHANGED); None on
    # a first press. Not part of the key.
    notice: Optional[str] = None


@dataclass(frozen=True)
class StartPlan:
    """What a Start does: refuse, describe a collision, or launch."""
    kind: str                       # refuse | collision | launch
    refusal: Optional[RefusalView]
    collision: Optional[CollisionView]
    config: Optional[Mapping[str, Any]]
    outdir: Optional[str]
    resume: bool
    archive: bool


def collision_view(outdir: str, found: Sequence[str], *,
                   has_metadata: bool = True,
                   input_match: Optional[bool] = None,
                   watchlist_match: Optional[bool] = None,
                   settings_diff=None, realtime: bool = False
                   ) -> CollisionView:
    """Describe the results in ``outdir`` as Dash's dialog does.

    The sections follow Dash's order: the run record or the input (red),
    the watchlist and the settings (amber, only with a run record).
    Continue is offered only with a run record that records the same input
    or none (Correction R10).
    """
    sections = []
    if not has_metadata:
        sections.append(("danger", NO_RECORD_HEADING, NO_RECORD_SENTENCE))
    elif input_match is False:
        sections.append(("danger", INPUT_DIFFERS_HEADING, INPUT_DIFFERS_SENTENCE))
    rows: Tuple[str, ...] = ()
    if has_metadata and watchlist_match is False:
        sections.append(("warning", WATCHLIST_DIFFERS_HEADING,
                         WATCHLIST_DIFFERS_SENTENCE))
    if has_metadata and settings_diff:
        sections.append(("warning", SETTINGS_DIFFER_HEADING,
                         SETTINGS_DIFFER_SENTENCE))
        rows = settings_rows(settings_diff)
    can_continue = bool(has_metadata) and input_match is not False
    key = hashlib.sha256(json.dumps(
        [outdir, list(found), bool(has_metadata), input_match,
         watchlist_match, list(rows)]).encode("utf-8")).hexdigest()[:16]
    return CollisionView(
        outdir=outdir, found=tuple(found), has_metadata=bool(has_metadata),
        input_match=input_match, watchlist_match=watchlist_match,
        settings_rows=rows, sections=tuple(sections),
        resume_text=resume_text(realtime) if can_continue else None,
        archive_text=ARCHIVE_TEXT, cancel_text=CANCEL_TEXT,
        can_continue=can_continue, key=key)


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------

def _refuse(title: str, message: str, code: str, level: str = "danger"
            ) -> StartPlan:
    return StartPlan(kind="refuse",
                     refusal=RefusalView(title, message, code, level),
                     collision=None, config=None, outdir=None, resume=False,
                     archive=False)


def _entries_for(config: Mapping[str, Any], entries) -> list:
    """The enabled watchlist, read as the readiness service reads it when
    the caller passes none."""
    if entries is not None:
        return list(entries)
    try:
        return watchlist_entries_snapshot(dict(config))
    except Exception:
        return []


def readiness_fingerprint_for(config: Mapping[str, Any], entries=None) -> str:
    """The readiness fingerprint of ``config`` and the enabled watchlist
    (``entries``; None reads it as the service does), as passed, before the
    run's folder is derived (ruling 4)."""
    return readiness_fingerprint(dict(config), _entries_for(config, entries))


def readiness_describes(config: Mapping[str, Any],
                        readiness: Optional[ReadinessSnapshot],
                        entries=None) -> bool:
    """True when ``readiness`` is a computed result for ``config`` (see
    ``readiness_fingerprint_for``)."""
    return (readiness is not None and readiness.checked
            and readiness.fingerprint == readiness_fingerprint_for(
                config, entries))


def readiness_refusal(config: Mapping[str, Any],
                      readiness: Optional[ReadinessSnapshot],
                      entries) -> Optional[RefusalView]:
    """Why readiness refuses ``config``, or None to proceed.

    The snapshot opens the gate only when its fingerprint is that of
    ``config`` and ``entries`` as passed, before the run's folder is
    derived (ruling 4), and no critical check failed. An operator override
    (``start_without_readiness``) opens it whatever the snapshot says.
    """
    from nanometa_live.app.utils.start_gate import (
        readiness_blocks_start,
        readiness_overridden,
        refusal_message,
    )
    if readiness_overridden(dict(config)):
        return None
    if readiness is None or not readiness.checked:
        return RefusalView(NOT_READY_TITLE,
                           refusal_message(readiness_blocks_start(None, dict(config))),
                           "not_ready", "danger")
    if not readiness_describes(config, readiness, entries):
        return RefusalView(READINESS_OTHER_CONFIG_TITLE, READINESS_OTHER_CONFIG,
                           "readiness_other_config", "info")
    blockers = readiness_blocks_start(readiness.state, dict(config))
    if blockers:
        return RefusalView(NOT_READY_TITLE, refusal_message(blockers),
                           "not_ready", "danger")
    return None


def _run_outdir(config: Mapping[str, Any]) -> str:
    """The run's folder, as Dash's first Start derived it."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    return (resolve_run_outdir(config)
            or config.get("results_output_directory")
            or config.get("main_dir")
            or "")


def _same_folder(a: Optional[str], b: str) -> bool:
    return bool(a) and os.path.abspath(a) == os.path.abspath(b)


def _describe(backend, outdir: str, found, config: Mapping[str, Any]
              ) -> CollisionView:
    return collision_view(
        outdir, found,
        has_metadata=backend.read_run_metadata(outdir) is not None,
        input_match=backend.fingerprint_matches(outdir, dict(config)),
        watchlist_match=backend.watchlist_matches(outdir),
        settings_diff=backend.analysis_settings_diff(outdir, dict(config)),
        realtime=config.get("processing_mode") == "realtime")


def _launch(config, outdir, *, resume=False, archive=False) -> StartPlan:
    return StartPlan(kind="launch", refusal=None, collision=None, config=config,
                     outdir=outdir, resume=resume, archive=archive)


def in_progress_refusal(deciding: bool) -> RefusalView:
    """A start or stop is in progress: Dash's "Please wait" at a first
    press, "Already in progress" at a decision. Also the answer when the
    backend's own guard refuses a start the plan allowed (another start
    began between the plan and the launch)."""
    if deciding:
        return RefusalView(IN_PROGRESS_AT_DECISION_TITLE, IN_PROGRESS,
                           "in_progress", "warning")
    return RefusalView(IN_PROGRESS_AT_START_TITLE, IN_PROGRESS,
                       "in_progress", "info")


def not_understood_refusal() -> RefusalView:
    """A decision whose request could not be read."""
    return RefusalView(NOT_UNDERSTOOD_TITLE, NOT_UNDERSTOOD, "not_understood",
                       "warning")


def _transition_refusal(status, backend, deciding: bool
                        ) -> Optional[RefusalView]:
    """A start or stop in progress, or a run already active."""
    if backend.transition_in_progress():
        return in_progress_refusal(deciding)
    if (status or {}).get("running"):
        return RefusalView(RUNNING_TITLE, RUNNING, "in_progress", "info")
    return None


def _import_refusal(config: Mapping[str, Any]) -> Optional[RefusalView]:
    """A bundle import holds the preparation lock of the installation the
    configuration names: a run started now would read genomes, the conda
    cache and a configuration being replaced."""
    if import_running(NanometaPaths.from_config(config).data_dir):
        return RefusalView(IMPORT_RUNNING_TITLE, IMPORT_RUNNING,
                           "import_running", "warning")
    return None


def _validation_refusal(config: Mapping[str, Any]) -> Optional[RefusalView]:
    """An on-demand validation runs in the installation the configuration
    names, or the Nextflow of one whose application is gone: a run started
    now would be a second Nextflow in the same launch and work folder."""
    running = running_validation(NanometaPaths.from_config(config).data_dir)
    if running is not None:
        return RefusalView(VALIDATION_RUNNING_TITLE, running_sentence(running),
                           "validation_running", "warning")
    return None


def _as_plan(refusal: RefusalView) -> StartPlan:
    return _refuse(refusal.title, refusal.message, refusal.code, refusal.level)


def _collision(view: CollisionView, *, changed: bool = False) -> StartPlan:
    """A collision; ``changed`` when it answers a decision made on another
    description, which the dialog then says."""
    if changed:
        view = replace(view, notice=COLLISION_CHANGED)
    return StartPlan(kind="collision", refusal=None, collision=view,
                     config=None, outdir=view.outdir, resume=False, archive=False)


def _not_understood() -> StartPlan:
    return _as_plan(not_understood_refusal())


def _decide(decision: str, view: CollisionView, launch_config) -> StartPlan:
    """Archive or Continue, for the description the dialog showed."""
    outdir = view.outdir
    if decision == "archive":
        return _launch(launch_config, outdir, archive=True)
    if not view.has_metadata:
        return _refuse(RESUME_NOT_ALLOWED_TITLE, RESUME_WITHOUT_RECORD,
                       "resume_without_record")
    if view.input_match is False:
        return _refuse(RESUME_NOT_ALLOWED_TITLE, INPUT_DIFFERS, "input_differs")
    return _launch(launch_config, outdir, resume=True)


def plan_start(*, config: Optional[Mapping[str, Any]],
               status: Optional[Mapping[str, Any]],
               readiness: Optional[ReadinessSnapshot],
               entries, decision: Optional[str] = None,
               decided_outdir: Optional[str] = None,
               decided_key: Optional[str] = None, backend) -> StartPlan:
    """What a Start, or a collision decision, does (see the module docstring).

    ``readiness`` is the readiness service's ``latest()``; ``entries`` the
    enabled watchlist (``watchlist_entries_snapshot``; None reads it as the
    service does). ``decision`` is None for a press of Start, else
    ``"archive"`` or ``"continue"`` with ``decided_outdir`` and
    ``decided_key``, the folder and the ``CollisionView.key`` the dialog
    showed.
    """
    if ((decision is not None and decision not in DECISIONS)
            or not (decided_outdir is None or isinstance(decided_outdir, str))
            or not (decided_key is None or isinstance(decided_key, str))):
        return _not_understood()
    deciding = decision is not None
    if not config:
        return _refuse(NO_CONFIG_TITLE, NO_CONFIG_AT_DECISION if deciding
                       else NO_CONFIG_AT_START, "no_config")
    if config.get("visualization_only"):
        return _refuse(VISUALIZATION_ONLY_TITLE, VISUALIZATION_ONLY,
                       "visualization_only", "info")
    refusal = (_transition_refusal(status, backend, deciding)
               or _import_refusal(config)
               or _validation_refusal(config)
               or readiness_refusal(config, readiness, entries))
    if refusal is not None:
        return _as_plan(refusal)
    outdir = _run_outdir(config)
    if not outdir:
        return _refuse(NO_FOLDER_TITLE, NO_FOLDER, "no_folder")
    orphan = backend.read_orphan_run(outdir)
    if orphan:
        return _refuse(ORPHAN_TITLE, backend._orphan_message(orphan), "orphan")
    launch_config = dict(config, results_output_directory=outdir)
    found = backend.detect_existing_results(outdir)
    view = _describe(backend, outdir, found, launch_config) if found else None
    if deciding and not _same_folder(decided_outdir, outdir):
        # The run's folder is not the one the dialog showed: describe the
        # new one, or ask for the dialog again; never launch there unseen.
        return (_collision(view, changed=True) if view is not None
                else _not_understood())
    if view is None:
        # Nothing to archive or continue (a first press, or the folder shown
        # was emptied since the dialog): a fresh run, as a first Start.
        return _launch(launch_config, outdir)
    if not deciding or decided_key != view.key:
        return _collision(view, changed=deciding)
    return _decide(decision, view, launch_config)


def plan_stop(*, status: Optional[Mapping[str, Any]], backend
              ) -> Optional[RefusalView]:
    """Why a Stop is refused, or None to stop."""
    if backend.transition_in_progress():
        return in_progress_refusal(False)
    if not (status or {}).get("running"):
        return RefusalView(NOT_RUNNING_TITLE, NOT_RUNNING, "not_running", "info")
    return None


def _start_unavailable_reason(config, status, readiness, entries
                              ) -> Tuple[Optional[str], bool]:
    """Why Start is not available (None when it is), and whether that comes
    from a lock: its release is announced by no event."""
    if not config:
        return NO_CONFIG_AT_START, False
    if config.get("visualization_only"):
        return VISUALIZATION_ONLY, False
    if status.get("starting"):
        return IN_PROGRESS, False
    if status.get("running"):
        return RUNNING, False
    locked = _import_refusal(config) or _validation_refusal(config)
    if locked is not None:
        return locked.message, True
    refusal = readiness_refusal(config, readiness, entries)
    return refusal.message if refusal is not None else None, False


def run_controls(*, config: Optional[Mapping[str, Any]],
                 status: Optional[Mapping[str, Any]],
                 readiness: Optional[ReadinessSnapshot],
                 entries) -> Dict[str, Any]:
    """Whether Start and Stop are available, and why Start is not.

    The reasons are ``plan_start``'s sentences for the same inputs. A start
    in flight (``status["starting"]``) makes both unavailable; a stop in
    flight is not in the status, so Stop stays available during it and the
    Stop itself is refused (``plan_stop``).

    ``start["recheck"]``: the reason ends without an event (a bundle import or
    an on-demand validation, which can run in another process), so whoever
    shows it has to ask again.
    """
    status = status or {}
    running = bool(status.get("running"))
    reason, recheck = _start_unavailable_reason(config, status, readiness, entries)
    return {
        "start": {"available": reason is None, "label": START_LABEL,
                  "reason": reason, "recheck": recheck},
        "stop": {"available": running and not status.get("starting"),
                 "label": STOP_LABEL},
    }
