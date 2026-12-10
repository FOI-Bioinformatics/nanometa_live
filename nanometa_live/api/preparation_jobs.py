"""The Preparation page's writes and jobs (plan 4e, Task 8; design decisions
3 to 7 and 13).

Jobs, each cancellable (``POST /jobs/{id}/cancel``) and each holding the
installation's preparation lock as ``v2`` while it runs
(``core/workflow/preparation_runs.py``; a second start anywhere is refused
at once naming the holder, never queued):

- ``preparation`` (``POST /preparation/run``): one stage or Run All through
  the stage entry points; each record is written to the project's records
  file as it is produced. Cancel is asked between stages and, inside the
  genome and BLAST stages, between items: the engine's ``cancelled`` asks
  the job manager whether a cancel was requested for this job
  (``JobManager.cancel_requested``). A stage that never started because of a
  cancel leaves no record; one that started leaves its ``cancelled`` record
  (ruling R3).
- ``genome_download`` (``POST /preparation/genomes/download``): one genome
  of the switched-on watchlist, fetched then given its BLAST database;
  refused in offline mode before any job starts (D7). Writes no record.
- ``genome_import`` (``POST /preparation/genomes/import`` and
  ``/import-mapped``): FASTA files from a folder or an archive (``.tar.gz``,
  ``.tgz``, ``.tar``, ``.zip``) and the files of the last import mapped to
  taxids; cancel is asked between files. An archive is extracted into the
  data folder's ``.genome_import_staging`` and kept there while some of its
  files wait for a taxid.

Each job ends by making this process follow what it wrote
(``live_mappings.after_preparation``), and states an outcome that names no
path: ``GET /jobs`` is readable from another computer (D5). A cancelled job
ends ``cancelled`` with a sentence saying what was kept.

Without a job, within the request: the deletes (``DELETE
/preparation/genomes/{taxid}``, ``DELETE /preparation/genomes?count=N``)
act on the genome folder the view counts (ruling R9), take the lock and are
refused during an analysis or an on-demand validation (D13), Delete all
also when the count differs from the one the confirmation showed (D6); the
profile override is saved or cleared and pushed to the live profile;
``POST /preparation/readiness-check`` submits the readiness service with
the configuration service's configuration and the live watchlist.

Nothing here runs in the hub's tick.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from nanometa_live.api.jobs import JobCancelled, JobFailed, JobManager
from nanometa_live.api.models.preparation import (
    PrepChanged, PrepJobStarted, PrepUnrecognisedFile,
    PrepUnrecognisedResponse, PreparationRefusal)
from nanometa_live.api import preparation_words as words
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import preparation_runs as runs
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, current_holder)
from nanometa_live.viewmodels import preparation as vp

logger = logging.getLogger(__name__)

KIND_PREPARATION = "preparation"
KIND_DOWNLOAD = "genome_download"
KIND_IMPORT = "genome_import"
HOLDER = "v2"

#: The data folder's staging folder of an extracted archive.
STAGING_NAME = ".genome_import_staging"

Answer = Tuple[int, Any]


class _Refusal(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def refused(code: str, detail: str) -> Answer:
    return 409, PreparationRefusal(code=code, title=words.TITLES[code],
                                   detail=detail)


def _busy(sentence: str):
    raise _Refusal("busy", sentence)


class _Cancel:
    """A job's cancel question: True once a cancel was requested for the
    job. The engine asks it between items; ``say`` sets the progress text
    and notes a cancel that ``report()`` announces, so no ``JobCancelled``
    is raised inside the engine (it would read as a failed stage)."""

    def __init__(self, jobs: JobManager):
        self.jobs = jobs
        self.job_id: Optional[str] = None
        self.requested = False

    def __call__(self) -> bool:
        if not self.requested and self.job_id is not None:
            self.requested = self.jobs.cancel_requested(self.job_id)
        return self.requested

    def reporter(self, report: Callable[[str], None]) -> Callable[[str], None]:
        def say(text: str) -> None:
            try:
                report(text)
            except JobCancelled:
                self.requested = True
        return say


def _follow(config: Mapping[str, Any]) -> None:
    """Make this process follow what a job wrote (looked up at call time)."""
    from nanometa_live.core.taxonomy import live_mappings
    live_mappings.after_preparation(dict(config))


def cache_dir_of(config: Mapping[str, Any]) -> str:
    """The genome folder preparation uses and the view counts: the
    configured genome folder, else the data folder (R9)."""
    return (config.get("genome_cache_dir")
            or str(NanometaPaths.from_config(dict(config)).data_dir))


def genome_manager_for(config: Mapping[str, Any]):
    """A writable genome manager of exactly the folder the view counts: the
    process's manager when it serves that folder, else the manager rebuilt
    for it (R9). For a job, which may scan and build."""
    from nanometa_live.core.utils.genome_manager import get_genome_manager
    return get_genome_manager(cache_dir_of(config),
                              offline_mode=vp.offline_mode(config))


def deleting_manager_for(config: Mapping[str, Any]):
    """The genome manager a delete acts through, for exactly the folder the
    view counts (R9): the process's manager when it serves that folder, else
    a manager of that folder that loads its metadata and nothing more
    (``scan=False``: no scan, no BLAST build, no leftover sweep). The
    process's manager is never constructed or replaced by a delete."""
    from nanometa_live.core.utils import genome_manager as gm
    folder = Path(os.path.expanduser(cache_dir_of(config))).resolve()
    held = gm._genome_manager
    if held is not None and Path(held.cache_dir) == folder:
        return held
    return gm.GenomeDownloadManager(str(folder),
                                    offline_mode=vp.offline_mode(config),
                                    scan=False)


# --------------------------------------------------------------------------- #
# The jobs
# --------------------------------------------------------------------------- #

def _progress_text(stage: str, progress) -> str:
    detail = progress.stage_detail or ""
    if stage == "all":
        head = (f"{progress.stage_label} ({progress.stage_index + 1}/"
                f"{progress.total_stages})")
    else:
        head = progress.stage_label
    return f"{head}: {detail}" if detail else head


def preparation_job(config: Dict[str, Any], stage: str, skip_existing: bool,
                    cancel: _Cancel) -> Callable[[Callable[[str], None]], str]:
    """One stage, or Run All (``stage`` ``all``), under the lock."""
    what = words.RUN_ALL_WHAT if stage == "all" else STAGE_LABELS[PrepStage(stage)]

    def run(report: Callable[[str], None]) -> str:
        say = cancel.reporter(report)
        say(words.STARTING)
        progress = lambda p: say(_progress_text(stage, p))  # noqa: E731
        ran = False
        try:
            if stage == "all":
                result = runs.run_all_stages(
                    config, holder=HOLDER, what=what,
                    skip_existing=skip_existing, progress_callback=progress,
                    cancelled=cancel)
            else:
                result = runs.run_stages(
                    config, [PrepStage(stage)], holder=HOLDER, what=what,
                    skip_existing=skip_existing, progress_callback=progress,
                    cancelled=cancel)
            ran = result.busy is None
        finally:
            if ran:
                _follow(config)
        if result.busy is not None:
            raise JobFailed(result.busy)
        return _run_outcome(stage, result.records, cancel())
    return run


def _stated(record) -> str:
    """A record's sentence under its stage's name (once: a failure's
    sentence already starts with it)."""
    label = STAGE_LABELS[PrepStage(record.stage)]
    if record.sentence.startswith(label):
        return record.sentence
    return f"{label}: {record.sentence}"


def _run_outcome(stage: str, ran, cancel_requested: bool) -> str:
    """The job's outcome, or ``JobCancelled``/``JobFailed`` carrying it."""
    from nanometa_live.core.workflow.preparation_records import run_succeeded
    if stage != "all":
        if not ran:
            raise JobCancelled(words.CANCELLED_BEFORE_STAGE)
        record = ran[0]
        sentence = _stated(record)
        if record.level == "cancelled" or cancel_requested:
            raise JobCancelled(sentence)
        if record.level == "failed":
            raise JobFailed(sentence)
        return sentence
    if not ran:
        raise JobCancelled(words.CANCELLED_BEFORE_STAGE)
    planned = len(PrepStage)
    notes = " ".join(_stated(r) for r in ran
                     if r.level not in ("done", "skipped"))
    count = words.ran_count(len(ran), planned)
    if cancel_requested or any(r.level == "cancelled" for r in ran):
        raise JobCancelled(" ".join(filter(None, (
            f"Preparation cancelled: {count}", notes))))
    if not run_succeeded(ran):
        raise JobFailed(" ".join(filter(None, (
            f"Preparation failed: {count}", notes))))
    if notes:
        return f"Preparation completed with warnings: {count} {notes}"
    return f"Preparation complete: {count}"


def download_job(config: Dict[str, Any], entry: Mapping[str, Any], taxid: int,
                 name: str, cancel: _Cancel
                 ) -> Callable[[Callable[[str], None]], str]:
    """Fetch one genome, then build its BLAST database, under the lock."""
    def run(report: Callable[[str], None]) -> str:
        say = cancel.reporter(report)

        def work() -> str:
            from nanometa_live.core.taxonomy.database_profile import (
                kingdom_hint_for_database)
            from nanometa_live.core.workflow.mobile_lab_preparer import (
                download_entry)
            manager = genome_manager_for(config)
            say(words.FETCHING.format(name=name))
            got = manager.download_genomes_batch(
                [download_entry(entry)], max_workers=1,
                kingdom_hint=kingdom_hint_for_database(config),
                cancelled=cancel)
            if taxid not in got:
                raise JobCancelled(words.CANCELLED_BEFORE_FETCH)
            if not got[taxid]:
                raise JobFailed(words.NOT_FETCHED.format(name=name))
            if cancel():
                raise JobCancelled(words.FETCHED_CANCELLED.format(name=name))
            say(words.BUILDING.format(name=name))
            if manager.build_blast_db(taxid):
                return words.FETCHED_AND_BUILT.format(name=name)
            return words.FETCHED_NOT_BUILT.format(name=name)

        try:
            return runs.locked(config, HOLDER, words.DOWNLOAD_WHAT, work,
                               _job_busy)
        finally:
            _follow(config)
    return run


def _job_busy(sentence: str):
    raise JobFailed(sentence)


@dataclass
class _Pending:
    """The files of the last folder or archive import that wait for a taxid
    (name to path), and the staging folder they sit in (an archive's)."""
    source: Optional[str] = None
    files: Dict[str, str] = field(default_factory=dict)
    staging: Optional[Path] = None


def _remove(folder: Optional[Path]) -> None:
    if folder is not None:
        shutil.rmtree(folder, ignore_errors=True)


def import_job(config: Dict[str, Any], kind: str, path: str, cancel: _Cancel,
               held: "PreparationWrites"
               ) -> Callable[[Callable[[str], None]], str]:
    """Import the FASTA files of a folder or an archive, under the lock."""
    def run(report: Callable[[str], None]) -> str:
        say = cancel.reporter(report)

        def work() -> str:
            manager = genome_manager_for(config)
            staging = None
            folder = Path(path)
            held.replace_pending(_Pending())
            if kind == "archive":
                say(words.EXTRACTING)
                staging = _staging_dir(config)
                _remove(staging)
                folder = _extract(path, staging)
            say(words.IMPORTING)
            try:
                imported, unrecognised = manager.import_genomes_from_directory(
                    str(folder), cancelled=cancel)
            except ValueError:
                _remove(staging)
                raise JobFailed(words.FOLDER_GONE) from None
            files = {u["filename"]: u["path"] for u in unrecognised}
            if files:
                held.replace_pending(_Pending(kind, files, staging))
            else:
                _remove(staging)
            if cancel():
                raise JobCancelled(words.import_cancelled(imported))
            return words.import_outcome(imported, list(files), kind)

        try:
            return runs.locked(config, HOLDER, words.IMPORT_WHAT, work,
                               _job_busy)
        finally:
            _follow(config)
    return run


def _staging_dir(config: Mapping[str, Any]) -> Path:
    return NanometaPaths.from_config(dict(config)).data_dir / STAGING_NAME


def _extract(path: str, staging: Path) -> Path:
    import tarfile
    import zipfile
    from nanometa_live.core.utils.genome_manager import extract_genome_archive
    try:
        return extract_genome_archive(path, staging / "archive")
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError,
            ValueError) as exc:
        _remove(staging)
        logger.warning("Genome archive not extracted: %s: %s",
                       type(exc).__name__, exc)
        raise JobFailed(words.ARCHIVE_UNREADABLE.format(
            kind=type(exc).__name__)) from None


def mapped_job(config: Dict[str, Any], files: List[Tuple[str, str, int]],
               cancel: _Cancel, held: "PreparationWrites"
               ) -> Callable[[Callable[[str], None]], str]:
    """Import the waiting files with the taxids given, one at a time."""
    def run(report: Callable[[str], None]) -> str:
        say = cancel.reporter(report)

        def work() -> str:
            manager = genome_manager_for(config)
            imported: List[str] = []
            failed = 0
            for index, (name, path, taxid) in enumerate(files, start=1):
                if cancel():
                    break
                say(words.IMPORTING_ONE.format(index=index, total=len(files),
                                               name=name))
                if manager.import_genome_with_taxid(path, taxid):
                    imported.append(name)
                else:
                    failed += 1
            held.mapped_done(imported)
            if cancel():
                raise JobCancelled(words.import_cancelled(len(imported)))
            return words.mapped_outcome(len(imported), failed)

        try:
            return runs.locked(config, HOLDER, words.IMPORT_WHAT, work,
                               _job_busy)
        finally:
            _follow(config)
    return run


# --------------------------------------------------------------------------- #
# The routes' decisions
# --------------------------------------------------------------------------- #

class PreparationWrites:
    """What the Preparation write routes read and act on: the hub (the
    backend status a delete is refused by), the configuration service, the
    job manager, the readiness service, the job of this process that runs
    (one at a time) and the files waiting for a taxid."""

    def __init__(self, hub, config_service, jobs: JobManager, readiness) -> None:
        self.hub = hub
        self.config_service = config_service
        self.jobs = jobs
        self.readiness = readiness
        self._lock = threading.Lock()
        self._active: Optional[Tuple[str, str]] = None   # (job id, what)
        self._pending = _Pending()

    # --- shared --------------------------------------------------------- #

    def _state(self) -> Tuple[Dict[str, Any], Mapping[str, Any]]:
        snap = self.hub.snapshot()
        status = snap.status or {}
        return self.config_service.effective_config(status), status

    def _ensure_free(self, config: Mapping[str, Any]) -> None:
        """``busy`` when a preparation of this process is queued or runs, or
        any process holds the installation's lock."""
        if self._active is not None:
            view = self.jobs.get(self._active[0])
            if view is not None and view.state in ("queued", "running"):
                raise _Refusal("busy", busy_sentence(HOLDER, self._active[1]))
        held = current_holder(NanometaPaths.from_config(dict(config)).data_dir)
        if held is not None:
            raise _Refusal("busy", busy_sentence(*held))

    def _recheck(self) -> None:
        """Resubmit readiness with the genome set changed, so the checklist
        follows a job or a delete within one check, not the probe window
        (final review of plan 4e, B-M3). The configuration is the one held
        now: an Apply made while a job ran must not be replaced by the
        configuration the job started with. Never raises."""
        try:
            self.readiness.submit(dict(self._state()[0]), genome_changed=True)
        except Exception as exc:  # noqa: BLE001 -- a check is not the job
            logger.warning("Readiness was not resubmitted: %s",
                           type(exc).__name__)

    def _rechecked(self, run: Callable) -> Callable:
        """``run`` followed by a readiness resubmit, whatever its outcome."""
        def job(report: Callable[[str], None]) -> str:
            try:
                return run(report)
            finally:
                self._recheck()
        return job

    def _submit(self, config: Mapping[str, Any], kind: str, what: str,
                make: Callable[[_Cancel], Callable]) -> Answer:
        with self._lock:
            self._ensure_free(config)
            cancel = _Cancel(self.jobs)
            job = self.jobs.submit(kind, self._rechecked(make(cancel)),
                                   cancellable=True)
            cancel.job_id = job.id
            self._active = (job.id, what)
        return 202, PrepJobStarted(job=job)

    # --- runs ------------------------------------------------------------ #

    def start_run(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", words.BODY_NOT_UNDERSTOOD)
        stage = body.get("stage")
        if stage != "all" and stage not in {s.value for s in PrepStage}:
            raise _Refusal("invalid", words.RUN_NOT_UNDERSTOOD)
        skip = body.get("skip_existing", stage == "all")
        if not isinstance(skip, bool):
            raise _Refusal("invalid", words.RUN_NOT_UNDERSTOOD)
        config, _status = self._state()
        what = words.RUN_ALL_WHAT if stage == "all" else STAGE_LABELS[PrepStage(stage)]
        return self._submit(config, KIND_PREPARATION, what, lambda cancel: (
            preparation_job(config, stage, skip, cancel)))

    # --- one genome ------------------------------------------------------ #

    def start_download(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", words.BODY_NOT_UNDERSTOOD)
        taxid = words.positive_int(body.get("genome_taxid"))
        if taxid is None:
            raise _Refusal("invalid", words.DOWNLOAD_NOT_UNDERSTOOD)
        config, _status = self._state()
        if vp.offline_mode(config):
            raise _Refusal("offline", words.OFFLINE_DOWNLOAD)
        from nanometa_live.core.watchlist.snapshot import (
            watchlist_entries_snapshot)
        from nanometa_live.viewmodels.preparation_genomes import (
            entry_name, genome_cache, switched_on_targets)
        targets = dict(switched_on_targets(watchlist_entries_snapshot(config)))
        entry = targets.get(taxid)
        if entry is None:
            raise _Refusal("unknown_genome", words.unknown_genome(taxid))
        name = entry_name(entry, taxid)
        # Read without constructing a manager (the job does that).
        if genome_cache(cache_dir_of(config)).has_genome(taxid):
            raise _Refusal("invalid", words.ALREADY_PRESENT.format(name=name))
        return self._submit(config, KIND_DOWNLOAD, words.DOWNLOAD_WHAT,
                            lambda cancel: download_job(config, entry, taxid,
                                                        name, cancel))

    # --- imports --------------------------------------------------------- #

    def start_import(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", words.BODY_NOT_UNDERSTOOD)
        kind = body.get("kind")
        if kind not in ("folder", "archive"):
            raise _Refusal("invalid", words.IMPORT_NOT_UNDERSTOOD)
        path = words.import_path(kind, body.get("path"))
        if isinstance(path, words.PathRefusal):
            raise _Refusal("invalid", path.sentence)
        config, _status = self._state()
        return self._submit(config, KIND_IMPORT, words.IMPORT_WHAT,
                            lambda cancel: import_job(config, kind, path,
                                                      cancel, self))

    def start_mapped(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", words.BODY_NOT_UNDERSTOOD)
        asked = words.mapped_files(body.get("files"))
        if asked is None:
            raise _Refusal("invalid", words.MAPPED_NOT_UNDERSTOOD)
        with self._lock:
            waiting = dict(self._pending.files)
        files = []
        for name, taxid in asked:
            if name not in waiting:
                raise _Refusal("invalid", words.not_waiting(name))
            files.append((name, waiting[name], taxid))
        config, _status = self._state()
        return self._submit(config, KIND_IMPORT, words.IMPORT_WHAT,
                            lambda cancel: mapped_job(config, files, cancel,
                                                      self))

    def replace_pending(self, pending: _Pending) -> None:
        with self._lock:
            old, self._pending = self._pending, pending
        if old.staging is not None and old.staging != pending.staging:
            _remove(old.staging)

    def mapped_done(self, names: List[str]) -> None:
        """Drop the files imported; the staging folder goes with the last."""
        with self._lock:
            for name in names:
                self._pending.files.pop(name, None)
            if self._pending.files:
                return
            staging, self._pending = self._pending.staging, _Pending()
        _remove(staging)

    def unrecognised(self) -> PrepUnrecognisedResponse:
        with self._lock:
            pending = self._pending
            names = sorted(pending.files)
        return PrepUnrecognisedResponse(
            source=pending.source if names else None,
            files=[PrepUnrecognisedFile(name=n) for n in names])

    # --- deletes --------------------------------------------------------- #

    def _deletable(self) -> Dict[str, Any]:
        from nanometa_live.viewmodels.preparation_texts import delete_refusal
        config, status = self._state()
        refusal = delete_refusal(
            status, NanometaPaths.from_config(dict(config)).data_dir)
        if refusal:
            raise _Refusal("running", refusal)
        with self._lock:
            self._ensure_free(config)
        return config

    def delete_one(self, text: str) -> Answer:
        taxid = words.positive_int_text(text)
        if taxid is None:
            raise _Refusal("invalid", words.GENOME_TAXID_NOT_UNDERSTOOD)
        config = self._deletable()

        def work() -> str:
            manager = deleting_manager_for(config)
            manager.reload_metadata()        # another process may have written
            meta = manager._metadata.get(taxid)
            if meta is None and not manager.has_genome(taxid):
                raise _Refusal("unknown_genome",
                               words.unknown_genome(taxid, deleting=True))
            name = (getattr(meta, "species_name", "") or f"taxid {taxid}")
            if not manager.delete_genome(taxid):
                raise _Refusal("not_saved", words.DELETE_FAILED)
            return words.DELETED_ONE.format(name=name, taxid=taxid)

        sentence = runs.locked(config, HOLDER, words.DELETE_WHAT, work, _busy)
        self._recheck()
        return 200, PrepChanged(sentence=sentence)

    def delete_all(self, count_text: Optional[str]) -> Answer:
        shown = words.count_int_text(count_text)
        if shown is None:
            raise _Refusal("invalid", words.COUNT_NOT_UNDERSTOOD)
        config = self._deletable()

        def work() -> str:
            from nanometa_live.core.watchlist.snapshot import (
                watchlist_entries_snapshot)
            from nanometa_live.viewmodels.preparation_genomes import (
                cached_metadata, delete_all_counts)
            from nanometa_live.viewmodels.preparation_texts import (
                delete_all_sentence)
            manager = deleting_manager_for(config)
            manager.reload_metadata()        # another process may have written
            now, outside = delete_all_counts(watchlist_entries_snapshot(config),
                                             cached_metadata(manager))
            if now != shown:
                raise _Refusal("count_changed", words.COUNT_CHANGED.format(
                    sentence=delete_all_sentence(now, outside)))
            return words.deleted_all(manager.delete_all_genomes(), now)

        sentence = runs.locked(config, HOLDER, words.DELETE_ALL_WHAT, work,
                               _busy)
        self._recheck()
        return 200, PrepChanged(sentence=sentence)

    # --- the override and Check Everything ------------------------------- #

    def set_override(self, body: Optional[Dict[str, Any]]) -> Answer:
        from nanometa_live.core.taxonomy.profile_override import (
            change_profile_override, override_profile)
        if body is None:
            raise _Refusal("invalid", words.BODY_NOT_UNDERSTOOD)
        ncbi, naming = body.get("taxids_are_ncbi"), body.get("nomenclature")
        if not isinstance(ncbi, bool) or naming not in ("ncbi", "gtdb", "unknown"):
            raise _Refusal("invalid", words.OVERRIDE_NOT_UNDERSTOOD)
        return self._override(lambda db: change_profile_override(
            db, override_profile(ncbi, naming)))

    def clear_override(self) -> Answer:
        from nanometa_live.core.taxonomy.profile_override import (
            change_profile_override)
        return self._override(lambda db: change_profile_override(db, None))

    def _override(self, change) -> Answer:
        config, _status = self._state()
        profile, sentence = change(str(config.get("kraken_db") or ""))
        if profile is None:
            raise _Refusal("invalid", sentence)
        return 200, PrepChanged(sentence=sentence)

    def readiness_check(self) -> Answer:
        config, _status = self._state()
        self.readiness.submit(config, force=True)
        return 202, PrepChanged(sentence=words.CHECK_STARTED)

    # --- the common answer ------------------------------------------------ #

    @staticmethod
    def answer(decide: Callable[[], Answer]) -> Answer:
        """Run ``decide`` and answer its refusal or an exception's type,
        never 500."""
        try:
            return decide()
        except _Refusal as refusal:
            return refused(refusal.code, refusal.detail)
        except Exception as exc:
            vp.log_failure_once("A preparation write route failed", exc)
            return refused("not_saved",
                           words.UNEXPECTED.format(kind=type(exc).__name__))
