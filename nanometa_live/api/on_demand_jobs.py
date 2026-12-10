"""An on-demand validation as a job of this server (plan 4g, Task 9; design
decisions 10, 12 to 14 and 17).

``POST /organisms/{taxid}/validate`` answers within the request: it asks
whether a validation may run (``on_demand.refusal``), finds the organism in
the Organisms view of the sample in view, which decides whether it is offered
(``can_validate``), and starts a cancellable job of kind
``on_demand_validation``. The request names the row only; which genome is used
is decided from the watchlist entry the row is.

The job takes the installation's validation lock as ``v2`` and then asks again
what runs, with the backend's status of that moment: an analysis takes its own
lock first and reads this one after it, so whichever came first is seen. The
engine (``core/workflow/on_demand_validator.py``) runs under the lock until
the results are read back. A cancel reaches it only as the question it asks
(``_Cancel``, or a request written for the held lock): reporting progress
raises nothing, so a validation whose pipeline has ended keeps its result.

No outcome or refusal names a path (``GET /jobs`` is readable from another
computer).
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from nanometa_live.api.deployment_jobs import _Cancel
from nanometa_live.api.jobs import JobCancelled, JobFailed, JobManager
from nanometa_live.api.models.on_demand import (
    OnDemandJobStarted, OnDemandRefusal, OnDemandResult)
from nanometa_live.api.preparation_jobs import HOLDER, _follow, cache_dir_of
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_taxids_are_ncbi)
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.watchlist.watchlist_manager import (
    get_watchlist_manager)
from nanometa_live.core.workflow import on_demand_validator as engine
from nanometa_live.core.workflow.validation_lock import (
    VALIDATION_RUNNING, ValidationBusy, validation_lock)
from nanometa_live.core.workflow.validation_models import (
    ValidationCancelled, ValidationFailed, ValidationTarget)
from nanometa_live.viewmodels import on_demand as words
from nanometa_live.viewmodels.organisms import ALL_SAMPLES, gather_organisms
from nanometa_live.viewmodels.preparation import log_failure_once

logger = logging.getLogger(__name__)

KIND = "on_demand_validation"
#: The most results kept (the job manager keeps at most 50 records).
RESULTS_MAX = 50

Answer = Tuple[int, Any]


class _Refused(Exception):
    def __init__(self, refusal: words.RunRefusal):
        super().__init__(refusal.sentence)
        self.refusal = refusal


def _invalid(sentence: str) -> _Refused:
    return _Refused(words.RunRefusal("invalid", words.TITLES["invalid"],
                                     sentence))


def _unexpected(sentence: str) -> words.RunRefusal:
    return words.RunRefusal("unexpected", words.UNEXPECTED_TITLE, sentence)


def _refused(refusal: words.RunRefusal) -> Answer:
    return 409, OnDemandRefusal.from_refusal(refusal)


def validate_request(taxid: str, body: Optional[Mapping[str, Any]]
                     ) -> Tuple[int, Optional[str], str]:
    """``(taxid, sample or None for all samples, method)`` of a request."""
    number = (int(taxid) if taxid.isascii() and taxid.isdigit()
              and len(taxid) <= 18 else 0)
    sample, method = (body or {}).get("sample"), (body or {}).get("method")
    if (body is None or not number
            or not (sample is None or isinstance(sample, str))
            or not isinstance(method, str)
            or method not in {m.value for m in words.METHODS}):
        raise _invalid(words.NOT_UNDERSTOOD)
    return number, None if sample in (None, "", ALL_SAMPLES) else sample, method


def _entry_of(manager_key: Optional[int]) -> Optional[Dict[str, Any]]:
    """The live watchlist's entry a watched card is, as a mapping."""
    if manager_key is None:
        return None
    return next((e for e in get_watchlist_manager()
                 .get_entries_with_toggle_state()
                 if e["manager_key"] == manager_key), None)


def find_target(view, taxid: int, sample: Optional[str], method: str
                ) -> Optional[ValidationTarget]:
    """The organism whose reads the Organisms view counts under ``taxid``, if
    the page offers Validate for it: a watched card first, which carries its
    entry, else a row of the report."""
    for row in view.watched:
        if row.can_validate and row.counted_taxid == taxid:
            return ValidationTarget(taxid, row.name, method, sample,
                                    _entry_of(row.entry_key))
    for row in view.rows:
        if row.can_validate and not row.watched and row.taxid == taxid:
            return ValidationTarget(taxid, row.name, method, sample)
    return None


class OnDemandWrites:
    """The decision of the validate route, its job and the results held."""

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
        self._results: "OrderedDict[str, OnDemandResult]" = OrderedDict()
        self._results_lock = threading.Lock()

    # --- state ------------------------------------------------------------ #

    def config_of(self, snap) -> Dict[str, Any]:
        """The configuration held, over the results folder the snapshot
        describes: the folder the pages show is the one validated."""
        return dict(self.config_service.effective_config(snap.status),
                    results_output_directory=snap.results_dir)

    def _status_now(self) -> Mapping[str, Any]:
        """The backend's status as it is now (the hub's is up to a tick
        old)."""
        if self.backend is not None:
            try:
                return dict(self.backend.get_status() or {})
            except Exception as exc:  # noqa: BLE001 -- fall back to the hub
                logger.debug("Backend status unreadable: %s",
                             type(exc).__name__)
        return dict(self.hub.snapshot().status or {})

    # --- results ---------------------------------------------------------- #

    def _keep(self, job_id: str, taxid: int, said: words.OutcomeWords) -> None:
        with self._results_lock:
            self._results[job_id] = OnDemandResult.from_words(taxid, said)
            while len(self._results) > RESULTS_MAX:
                self._results.popitem(last=False)

    def result(self, job_id: str) -> Optional[OnDemandResult]:
        with self._results_lock:
            return self._results.get(job_id)

    # --- the request ------------------------------------------------------ #

    def start(self, taxid: str, body: Optional[Mapping[str, Any]]) -> Answer:
        number, sample, method = validate_request(taxid, body)
        snap = self.hub.snapshot()
        config = self.config_of(snap)
        self._refuse(words.refusal(config, snap.status, target=None))
        target = self._target(snap, config, number, sample, method)
        self._refuse(words.refusal(config, snap.status, target=target))
        return self._submit(config, target)

    @staticmethod
    def _refuse(refusal: Optional[words.RunRefusal]) -> None:
        if refusal is not None:
            raise _Refused(refusal)

    @staticmethod
    def _target(snap, config: Mapping[str, Any], taxid: int,
                sample: Optional[str], method: str) -> ValidationTarget:
        """The organism asked for. The sample is looked up in the hub's list
        before any report is read."""
        has_output = True
        if sample is not None:
            entry = next((s for s in snap.samples if s.name == sample), None)
            if entry is None:
                raise _invalid(words.UNKNOWN_SAMPLE)
            has_output = entry.has_output
        view = gather_organisms(config=config, sample=sample,
                                main_dir=snap.results_dir,
                                has_output=has_output)
        if view.state == "error":
            raise _Refused(_unexpected(words.VIEW_UNREAD))
        target = find_target(view, taxid, sample, method)
        if target is None:
            raise _invalid(words.not_offered_sentence(config, sample))
        return target

    def _ensure_free(self) -> None:
        """``busy`` while a validation of this server is queued or runs: it
        may not have taken the lock yet."""
        if self._active is not None:
            view = self.jobs.get(self._active[0])
            if view is not None and view.state in ("queued", "running"):
                raise _Refused(words.RunRefusal(
                    "busy", words.TITLES["busy"],
                    VALIDATION_RUNNING.format(organism=self._active[1])))

    def _submit(self, config: Mapping[str, Any], target: ValidationTarget
                ) -> Answer:
        with self._lock:
            self._ensure_free()
            cancel = _Cancel(self.jobs)

            def job(report: Callable[[str], None]) -> str:
                with self._lock:      # the submit below has finished
                    pass
                return self._run(config, target, cancel, report)

            view = self.jobs.submit(KIND, job, cancellable=True)
            cancel.job_id = view.id
            self._active = (view.id, target.name)
        return 202, OnDemandJobStarted(job=view)

    # --- the job ---------------------------------------------------------- #

    def _run(self, config: Mapping[str, Any], target: ValidationTarget,
             cancel: _Cancel, report: Callable[[str], None]) -> str:
        fetching = engine.FETCHING.format(name=target.name)
        fetched = []

        def say(text: str) -> None:
            if text == fetching:
                fetched.append(text)
            cancel.say(report, text)

        try:
            outcome = self._validate(config, target, cancel, say)
        except ValidationBusy as busy:
            raise JobFailed(busy.sentence) from None
        except ValidationCancelled:
            raise JobCancelled(words.CANCELLED) from None
        except ValidationFailed as failed:
            raise JobFailed(failed.sentence) from None
        finally:
            # A watched organism's genome goes into the cache the pages count
            # and the main run reads; another's is kept apart from it.
            if fetched and target.entry is not None:
                self._genomes_changed(config)
        said = words.outcome_words(outcome, target.sample)
        self._keep(cancel.job_id, target.taxid, said)
        # The results are in a folder the hub watches; it reads them now
        # rather than at its next tick.
        self.hub.wake()
        return said.sentence

    def _validate(self, config: Mapping[str, Any], target: ValidationTarget,
                  cancel: _Cancel, say: Callable[[str], None]):
        data_dir = NanometaPaths.from_config(dict(config)).data_dir
        with validation_lock(data_dir, holder=HOLDER,
                             organism=target.name) as held:
            refusal = words.activity_refusal(config, self._status_now())
            if refusal is not None:
                raise ValidationFailed(refusal.sentence)
            # The folder with the original reads is not named: the request
            # was refused unless the run kept its classified reads.
            validator = engine.OnDemandValidator(
                config["results_output_directory"],
                cache_dir=cache_dir_of(config),
                taxids_are_ncbi=loaded_database_taxids_are_ncbi())
            return validator.validate(
                target, dict(config), held=held, say=say,
                cancelled=lambda: cancel() or held.cancel_asked())

    def _genomes_changed(self, config: Mapping[str, Any]) -> None:
        """Make this process follow the genome cache, and ask readiness
        again with the configuration held now. Never raises."""
        _follow(config)
        try:
            self.readiness.submit(
                self.config_service.effective_config(
                    self.hub.snapshot().status), genome_changed=True)
        except Exception as exc:  # noqa: BLE001 -- a check is not the job
            logger.warning("Readiness was not resubmitted: %s",
                           type(exc).__name__)

    # --- answers ---------------------------------------------------------- #

    def answer(self, taxid: str, body: Optional[Mapping[str, Any]]) -> Answer:
        """``start``, with its refusal or an exception's type; never 500."""
        try:
            return self.start(taxid, body)
        except _Refused as refused:
            return _refused(refused.refusal)
        except Exception as exc:
            log_failure_once("The validation route failed", exc)
            return _refused(_unexpected(
                words.UNEXPECTED.format(kind=type(exc).__name__)))
