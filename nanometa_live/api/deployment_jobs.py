"""The Deployment page's writes (plan 4f, Task 7; design decisions 1 to 10
and 14, planning ruling P1): a bundle export, verify and import as jobs.

- ``bundle_export`` (``POST /deployment/export``): the route checks the
  request, the folder, the file name and an existing file, and answers
  within the request. The job's first phase, without the lock, checks the
  free space at the folder and in the staging area (the size estimate
  walks the bundle's sources) and the engine's prerequisites (a local
  pipeline checkout; ``docker info``, up to 30 s), then runs the readiness
  check for the selected engine: a shortfall (its sentence in the
  details' ``refusal``), critical problems or warnings the request did not
  confirm by name (``accept_warnings``) end it ``done`` with nothing
  written. Otherwise it exports under the installation's preparation lock
  as ``v2``. Cancellable; a cancel leaves no bundle, and a server that
  stops cancels it (``JobManager.shutdown``).
- ``bundle_verify`` (``POST /deployment/verify``): reads the bundle in a
  temporary folder and writes nothing; it takes no lock. Cancellable.
- ``bundle_import`` (``POST /deployment/import``): the route checks the
  bundle, the database folder, the free space and that no analysis or
  on-demand validation runs. Under the lock the job reads the backend's
  status again, imports, and adopts the bundle in this process
  (``adopt_imported_bundle``); readiness is then asked again with the
  genome set changed. Cancellable until its copy starts; from then on a
  cancel is refused with the copy's sentence (``JobManager.refuse_cancel``).

One deployment job runs at a time in this server. A job's outcome names no
path (``GET /jobs`` is readable from another computer); its details (the
paths, warnings, blockers, items to act on, warnings to confirm and the
adoption's notes) are read on this machine only, through ``detail``.
"""

from __future__ import annotations

import logging
import os
import stat
import tempfile
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from nanometa_live.api.jobs import JobCancelled, JobFailed, JobManager
from nanometa_live.api.models.deployment import (
    DeploymentDetail, DeploymentJobStarted, DeploymentRefusal)
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import bundle_manager as bm
from nanometa_live.core.workflow import preparation_runs as runs
from nanometa_live.core.workflow.bundle_adoption import adopt_imported_bundle
from nanometa_live.core.workflow.bundle_children import (
    BundleCancelled, BundleExists)
from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT, IMPORT_WHAT)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, current_holder)
from nanometa_live.viewmodels import deployment as vd
from nanometa_live.viewmodels import deployment_texts as texts
from nanometa_live.viewmodels.preparation import log_failure_once

logger = logging.getLogger(__name__)

#: Who holds the lock for a job of this server.
HOLDER = "v2"
#: The job kinds whose details ``GET /deployment/jobs/{id}`` serves.
KINDS = ("bundle_export", "bundle_verify", "bundle_import")
#: The most job details kept (the job manager keeps at most 50 records).
DETAILS_MAX = 50

Answer = Tuple[int, Any]


class _Refusal(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def refused(code: str, detail: str) -> Answer:
    return 409, DeploymentRefusal(code=code, title=texts.REFUSAL_TITLES[code],
                                  detail=detail)


def _invalid(sentence: str):
    raise _Refusal("invalid", sentence)


def _busy_failure(sentence: str):
    """A holder that took the lock after the route's check: the job fails
    with the busy sentence."""
    raise JobFailed(sentence)


class _Cancel:
    """A job's cancel question for the engine: True once a cancel was
    requested. ``reporter`` sets the progress text and notes a cancel that
    ``report()`` announces, so no ``JobCancelled`` is raised inside the
    engine (the engine stops at its next ``cancelled()``)."""

    def __init__(self, jobs: JobManager):
        self.jobs = jobs
        self.job_id: Optional[str] = None
        self.requested = False

    def __call__(self) -> bool:
        if not self.requested and self.job_id is not None:
            self.requested = self.jobs.cancel_requested(self.job_id)
        return self.requested

    def say(self, report: Callable[[str], None], text: str) -> None:
        try:
            report(text)
        except JobCancelled:
            self.requested = True

    def reporter(self, report: Callable[[str], None]) -> Callable[[str], None]:
        return lambda text: self.say(report, text)


@dataclass
class _Detail:
    """What a job found, filled while it runs; read on this machine only."""
    path: Optional[str] = None
    size_text: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)
    action_items: List[str] = field(default_factory=list)
    needs_confirmation: List[Dict[str, str]] = field(default_factory=list)
    notes: List[Dict[str, str]] = field(default_factory=list)
    restart_note: Optional[str] = None
    stage_links: List[Dict[str, str]] = field(default_factory=list)
    refusal: Optional[str] = None


@dataclass(frozen=True)
class ExportRequest:
    folder: str
    filename: str
    engine: str
    pre_warm: bool
    target_platform: Optional[str]
    replace: bool
    accept: frozenset

    @property
    def output(self) -> Path:
        return Path(self.folder) / self.filename


# --------------------------------------------------------------------------- #
# The request texts
# --------------------------------------------------------------------------- #

def _flag(body: Mapping[str, Any], key: str) -> Any:
    """A boolean of the body, False when absent; anything else is returned
    as it is, for the caller to refuse."""
    return body.get(key, False)


def export_request(body: Optional[Mapping[str, Any]]) -> ExportRequest:
    """The export request the body names, checked: a folder that exists
    and can be written, and a plain ``.tar.gz`` name. Raises ``_Refusal``."""
    if body is None:
        _invalid(texts.BODY_NOT_UNDERSTOOD)
    folder, filename = body.get("folder"), body.get("filename")
    engine, platform = body.get("engine", "conda"), body.get("target_platform")
    pre_warm, replace = _flag(body, "pre_warm"), _flag(body, "replace")
    accept = body.get("accept_warnings")
    platforms = {value for value, _label in texts.TARGET_PLATFORMS}
    if not (isinstance(folder, str) and isinstance(filename, str)
            and engine in texts.ENGINES and isinstance(pre_warm, bool)
            and isinstance(replace, bool)
            and (platform is None or platform in platforms)
            and (accept is None or (isinstance(accept, list) and all(
                isinstance(name, str) for name in accept)))):
        _invalid(texts.EXPORT_NOT_UNDERSTOOD)
    if not os.path.isabs(folder):
        _invalid(texts.FOLDER_NOT_ABSOLUTE)
    if not os.path.isdir(folder):
        _invalid(texts.FOLDER_NOT_FOUND)
    if not os.access(folder, os.W_OK):
        _invalid(texts.FOLDER_NOT_WRITABLE)
    if not texts.bundle_name_accepted(filename):
        _invalid(texts.NAME_NOT_ACCEPTED)
    containers = engine in texts.CONTAINER_ENGINES
    return ExportRequest(
        folder=folder, filename=filename, engine=engine,
        pre_warm=pre_warm and engine == "conda",
        target_platform=(platform or texts.TARGET_PLATFORMS[0][0])
        if containers else None,
        replace=replace, accept=frozenset(accept or ()))


def _bundle_file(path: Any) -> str:
    """An absolute path naming a regular ``.tar.gz`` or ``.tgz`` file."""
    if not (isinstance(path, str) and os.path.isabs(path)
            and path.endswith(texts.BUNDLE_SUFFIXES)):
        _invalid(texts.BUNDLE_NOT_ACCEPTED)
    try:
        regular = stat.S_ISREG(os.stat(path).st_mode)
    except (OSError, ValueError):
        regular = False
    if not regular:
        _invalid(texts.BUNDLE_NOT_ACCEPTED)
    return path


def _database_folder(path: Any) -> str:
    if not (isinstance(path, str) and os.path.isabs(path)
            and os.path.isdir(path)):
        _invalid(texts.KRAKEN_DB_NOT_FOLDER)
    return path


def verify_request(body: Optional[Mapping[str, Any]]
                   ) -> Tuple[str, Optional[str]]:
    """``(bundle, kraken_db or None)``. Raises ``_Refusal``."""
    if body is None:
        _invalid(texts.BODY_NOT_UNDERSTOOD)
    bundle, kraken_db = body.get("bundle"), body.get("kraken_db")
    if not isinstance(bundle, str) or not (
            kraken_db is None or isinstance(kraken_db, str)):
        _invalid(texts.VERIFY_NOT_UNDERSTOOD)
    return (_bundle_file(bundle),
            _database_folder(kraken_db) if kraken_db else None)


def import_request(body: Optional[Mapping[str, Any]]
                   ) -> Tuple[str, str, bool]:
    """``(bundle, kraken_db, force)``. Raises ``_Refusal``."""
    if body is None:
        _invalid(texts.BODY_NOT_UNDERSTOOD)
    bundle, kraken_db = body.get("bundle"), body.get("kraken_db")
    force = _flag(body, "force")
    if not (isinstance(bundle, str) and isinstance(kraken_db, str)
            and isinstance(force, bool)):
        _invalid(texts.IMPORT_NOT_UNDERSTOOD)
    return _bundle_file(bundle), _database_folder(kraken_db), force


def _free_bytes(path: Any) -> Optional[int]:
    """Free bytes on the volume of ``path`` (its nearest existing folder),
    or None when it cannot be read: the space checks are advisory and never
    refuse on their own failure."""
    import shutil

    candidate = Path(path)
    try:
        while not candidate.exists() and candidate.parent != candidate:
            candidate = candidate.parent
        return shutil.disk_usage(str(candidate)).free
    except (OSError, ValueError):
        return None


def readiness_rows(config: Mapping[str, Any], engine: str
                   ) -> Tuple[list, list]:
    """``(critical failures, warnings)`` of the readiness check of
    ``config`` (its ``pipeline_profile`` is the selected engine): the rows
    Dash's export shows before it starts."""
    from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot
    from nanometa_live.core.workflow.readiness_checker import ReadinessChecker

    config = dict(config)
    report = ReadinessChecker().check_readiness(
        config, watchlist_entries=watchlist_entries_snapshot(config))
    return list(report.critical_failures), list(report.warnings)


# --------------------------------------------------------------------------- #
# The writes
# --------------------------------------------------------------------------- #

class DeploymentWrites:
    """The Deployment write routes' decisions and their jobs."""

    def __init__(self, hub, config_service, jobs: JobManager, readiness,
                 backend=None):
        self.hub = hub
        self.config_service = config_service
        self.jobs = jobs
        self.readiness = readiness
        self.backend = backend
        # Serialises the busy check and the submit; a job takes it once
        # before it starts, so its cancel knows the job id.
        self._lock = threading.Lock()
        self._active: Optional[Tuple[str, str]] = None
        self._details: "OrderedDict[str, _Detail]" = OrderedDict()
        self._details_lock = threading.Lock()

    # --- state ------------------------------------------------------------ #

    def _state(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        snap = self.hub.snapshot()
        return (dict(self.config_service.effective_config(snap.status)),
                dict(snap.status or {}))

    def _status_now(self) -> Dict[str, Any]:
        """The backend's status as it is now (not the hub's, up to a tick
        old): an import checks it again under the lock."""
        if self.backend is not None:
            try:
                return dict(self.backend.get_status() or {})
            except Exception as exc:  # noqa: BLE001 -- fall back to the hub
                logger.debug("Backend status unreadable: %s", type(exc).__name__)
        return self._state()[1]

    def _ensure_free(self, config: Mapping[str, Any], lock_too: bool) -> None:
        """``busy`` while a deployment job of this server is queued or
        runs, and (``lock_too``) while any process holds the
        installation's lock."""
        if self._active is not None:
            view = self.jobs.get(self._active[0])
            if view is not None and view.state in ("queued", "running"):
                raise _Refusal("busy", busy_sentence(HOLDER, self._active[1]))
        if lock_too:
            held = current_holder(NanometaPaths.from_config(dict(config)).data_dir)
            if held is not None:
                raise _Refusal("busy", busy_sentence(*held))

    def _recheck(self) -> None:
        """Resubmit readiness with the genome set changed, with the
        configuration held now. Never raises."""
        try:
            self.readiness.submit(dict(self._state()[0]), genome_changed=True)
        except Exception as exc:  # noqa: BLE001 -- a check is not the job
            logger.warning("Readiness was not resubmitted: %s",
                           type(exc).__name__)

    def _submit(self, config: Mapping[str, Any], kind: str, what: str,
                make: Callable[[_Cancel, _Detail], Callable],
                lock_too: bool = True) -> Answer:
        with self._lock:
            self._ensure_free(config, lock_too)
            cancel, detail = _Cancel(self.jobs), _Detail()
            run = make(cancel, detail)

            def job(report: Callable[[str], None]) -> Optional[str]:
                with self._lock:      # the submit below has finished
                    pass
                return run(report)

            view = self.jobs.submit(kind, job, cancellable=True)
            cancel.job_id = view.id
            self._active = (view.id, what)
            with self._details_lock:
                self._details[view.id] = detail
                while len(self._details) > DETAILS_MAX:
                    self._details.popitem(last=False)
        return 202, DeploymentJobStarted(job=view)

    def detail(self, job_id: str) -> Optional[DeploymentDetail]:
        """A deployment job's details, or None for a job not held."""
        view = self.jobs.get(job_id)
        with self._details_lock:
            held = self._details.get(job_id)
        if view is None or held is None or view.kind not in KINDS:
            return None
        return DeploymentDetail.model_validate({
            "kind": view.kind, "state": view.state, "path": held.path,
            "size_text": held.size_text, "warnings": list(held.warnings),
            "blockers": list(held.blockers),
            "action_items": list(held.action_items),
            "needs_confirmation": list(held.needs_confirmation),
            "notes": list(held.notes), "restart_note": held.restart_note,
            "stage_links": list(held.stage_links), "refusal": held.refusal})

    # --- export ----------------------------------------------------------- #

    def start_export(self, body: Optional[Dict[str, Any]]) -> Answer:
        """Checks only what answers at once (the body, the folder, the file
        name, an existing file, a running deployment job or a holder of the
        lock); the size estimate's walk and the Docker probe (``docker
        info``, up to 30 s) are the job's first phase (plan 4f final review,
        I2)."""
        request = export_request(body)
        if (request.output.exists() or request.output.is_symlink()) \
                and not request.replace:
            raise _Refusal("exists", texts.FILE_EXISTS.format(
                name=request.filename))
        config, _status = self._state()
        return self._submit(config, "bundle_export", EXPORT_WHAT,
                            lambda cancel, detail: self._export_job(
                                config, request, cancel, detail))

    @staticmethod
    def _export_shortfall(config: Mapping[str, Any], request: ExportRequest
                          ) -> Optional[Tuple[str, str]]:
        """``(outcome, sentence)`` when the export cannot be written (not
        enough free space at the folder or in the staging area, or the
        engine's prerequisites missing), else None. The outcome names no
        path; the sentence goes to the details."""
        need = vd.estimate(config, request.engine, request.pre_warm).bytes
        if need:
            for where, sentence in (
                    (request.folder, texts.NO_SPACE_IN_FOLDER),
                    (tempfile.gettempdir(), texts.NO_SPACE_IN_STAGING)):
                free = _free_bytes(where)
                if free is not None and free < need:
                    return texts.EXPORT_NO_SPACE, sentence.format(
                        need=bm.human_size(need), free=bm.human_size(free))
        sentence = texts.container_prerequisite(request.engine, config,
                                                request.pre_warm)
        if sentence is not None:
            return texts.EXPORT_PREREQUISITE_MISSING, sentence
        return None

    def _export_job(self, config: Mapping[str, Any], request: ExportRequest,
                    cancel: _Cancel, detail: _Detail) -> Callable:
        def run(report: Callable[[str], None]) -> str:
            say = cancel.reporter(report)
            # First phase, without the lock: free space and prerequisites,
            # then the readiness check. Nothing is written before the lock.
            say(texts.CHECKING_EXPORT.format(engine=request.engine))
            shortfall = self._export_shortfall(config, request)
            if cancel():
                raise JobCancelled(texts.EXPORT_CANCELLED)
            if shortfall is not None:
                outcome, detail.refusal = shortfall
                return outcome
            say(texts.CHECKING_READINESS.format(engine=request.engine))
            checked = dict(config, pipeline_profile=request.engine)
            try:
                critical, warnings = readiness_rows(checked, request.engine)
            except Exception as exc:  # noqa: BLE001 -- stated, never raised
                log_failure_once("The export's readiness check failed", exc)
                raise JobFailed(texts.READINESS_CHECK_FAILED.format(
                    kind=type(exc).__name__))
            if cancel():
                raise JobCancelled(texts.EXPORT_CANCELLED)
            if critical:
                detail.blockers = [f"{r.name}: {r.message}" for r in critical]
                return texts.export_not_started(len(critical), len(warnings))
            if {w.name for w in warnings} - request.accept:
                detail.needs_confirmation = [
                    {"name": w.name, "message": w.message} for w in warnings]
                return texts.export_not_started(0, len(warnings))
            return runs.locked(config, HOLDER, EXPORT_WHAT, lambda: self._write(
                config, request, cancel, say, detail), _busy_failure)
        return run

    @staticmethod
    def _write(config: Mapping[str, Any], request: ExportRequest,
               cancel: _Cancel, say: Callable[[str], None],
               detail: _Detail) -> str:
        try:
            result = bm.BundleManager().export_bundle(
                str(request.output), dict(config),
                pipeline_path=texts.pipeline_checkout_hint(config),
                pre_warm_conda_envs=request.pre_warm,
                containerization=request.engine,
                target_platform=request.target_platform,
                progress_cb=say, cancelled=cancel, replace=request.replace)
        except BundleCancelled:
            raise JobCancelled(texts.EXPORT_CANCELLED)
        except BundleExists:
            raise JobFailed(texts.EXPORT_FILE_APPEARED)
        size = Path(result.path).stat().st_size
        detail.path, detail.size_text = str(result.path), bm.human_size(size)
        detail.warnings = list(result.warnings)
        return texts.export_written(size / (1024 * 1024), request.engine,
                                    len(result.warnings))

    # --- verify ----------------------------------------------------------- #

    def start_verify(self, body: Optional[Dict[str, Any]]) -> Answer:
        bundle, kraken_db = verify_request(body)
        config, _status = self._state()

        def make(cancel: _Cancel, detail: _Detail) -> Callable:
            def run(report: Callable[[str], None]) -> str:
                detail.path = bundle
                cancel.say(report, texts.VERIFYING)
                try:
                    result = bm.BundleManager().verify_bundle(
                        bundle, kraken_db, cancelled=cancel)
                except BundleCancelled:
                    raise JobCancelled(texts.VERIFY_CANCELLED)
                blockers = [str(b) for b in result.get("blockers") or []]
                detail.blockers = blockers
                detail.warnings = [str(w) for w in result.get("warnings") or []
                                   if w not in blockers]
                return texts.verify_outcome(result)
            return run

        # A verify writes nothing outside a temporary folder: no lock.
        return self._submit(config, "bundle_verify", texts.VERIFY_WHAT, make,
                            lock_too=False)

    # --- import ----------------------------------------------------------- #

    def start_import(self, body: Optional[Dict[str, Any]]) -> Answer:
        bundle, kraken_db, force = import_request(body)
        config, status = self._state()
        home = NanometaPaths.from_config(dict(config)).data_dir
        size, free = os.stat(bundle).st_size, _free_bytes(home)
        if free is not None and free < size * 3:
            raise _Refusal("space", texts.NO_SPACE_TO_IMPORT.format(
                size=bm.human_size(size), need=bm.human_size(size * 3),
                free=bm.human_size(free)))
        refusal = texts.import_refusal(status, home)
        if refusal is not None:
            raise _Refusal("running", refusal)

        def make(cancel: _Cancel, detail: _Detail) -> Callable:
            run = self._import_job(config, home, (bundle, kraken_db, force),
                                   cancel, detail)

            def rechecked(report: Callable[[str], None]) -> str:
                try:
                    return run(report)
                finally:
                    self._recheck()
            return rechecked

        return self._submit(config, "bundle_import", IMPORT_WHAT, make)

    def _import_job(self, config: Mapping[str, Any], home: Path,
                    request: Tuple[str, str, bool], cancel: _Cancel,
                    detail: _Detail) -> Callable:
        bundle, kraken_db, force = request
        late: List[bool] = []

        def run(report: Callable[[str], None]) -> str:
            def say(text: str) -> None:
                # From the copy on, a cancel is refused with its sentence;
                # one taken just before it is dropped and stated.
                if text == bm.COPY_NOT_CANCELLABLE and cancel.job_id \
                        and self.jobs.refuse_cancel(cancel.job_id, text):
                    late.append(True)
                cancel.say(report, text)

            detail.path = bundle
            say(texts.IMPORT_WAITING)
            result, notes = runs.locked(config, HOLDER, IMPORT_WHAT, lambda: (
                self._import(home, bundle, kraken_db, force, cancel, say)),
                _busy_failure)
            return self._import_outcome(result, notes, detail, late)
        return run

    def _import(self, home: Path, bundle: str, kraken_db: str, force: bool,
                cancel: _Cancel, say: Callable[[str], None]):
        """Under the lock: the activity again, the import, the adoption."""
        refusal = texts.import_refusal(self._status_now(), home)
        if refusal is not None:
            raise JobFailed(refusal)
        try:
            result = dict(bm.BundleManager().import_bundle(
                bundle, kraken_db, nanometa_home=str(home), force=force,
                progress_cb=say, cancelled=cancel, holder=HOLDER))
        except BundleCancelled:
            raise JobCancelled(texts.IMPORT_CANCELLED)
        if force:
            result["warnings"] = list(result.get("warnings") or []) + [
                texts.IMPORT_FORCED]
        notes = adopt_imported_bundle(result, self.config_service,
                                      holder=HOLDER, lock_held=True)
        return result, notes

    @staticmethod
    def _import_outcome(result: Mapping[str, Any], notes, detail: _Detail,
                        late: List[bool]) -> str:
        detail.warnings = [str(w) for w in result.get("warnings") or []]
        detail.action_items = texts.import_action_items(
            result, texts.REGENERATE_IN_V2)
        detail.stage_links = texts.mapping_stage_links(result)
        detail.notes = [{"sentence": n.sentence, "level": n.level}
                        for n in notes]
        if result.get("config_path"):
            detail.restart_note = bm.IMPORT_RESTART_NOTE.format(
                path=result["config_path"])
        to_act_on = len(detail.action_items) + sum(
            1 for n in notes if n.level != "info")
        success = bool(result.get("success"))
        outcome = (texts.import_outcome(success, to_act_on)
                   + (texts.IMPORT_CANCEL_CAME_LATE if late else ""))
        if not success:
            # An import that did not happen (a refused check, a configuration
            # that could not be written after the copy) ends failed, so it
            # never reads as a completed job; the detail stays readable.
            raise JobFailed(outcome)
        return outcome

    # --- answers ---------------------------------------------------------- #

    @staticmethod
    def answer(decide: Callable[[], Answer]) -> Answer:
        """Run ``decide`` and answer its refusal or an exception's type,
        never 500."""
        try:
            return decide()
        except _Refusal as refusal:
            return refused(refusal.code, refusal.detail)
        except Exception as exc:
            log_failure_once("A deployment write route failed", exc)
            return refused("not_saved",
                           texts.UNEXPECTED.format(kind=type(exc).__name__))
