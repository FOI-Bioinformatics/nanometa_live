"""Watchlist import, Verify Taxonomy IDs and the species lookup as jobs
(plan 4d, Task 9; design decisions 2b, 3 and 10).

Three write routes, each behind the write guard (``require_write``; a page
from another computer starts nothing, C14), answer within the request:
202 ``WatchlistJobStarted {job}`` or 409 ``WatchlistJobRefusal {code,
title, detail}`` decided before any job starts; never 422 or 500.

- ``POST /watchlist/imports?name=<file name>&replace=<bool>``: the request
  body is the YAML file, at most ``MAX_IMPORT_BYTES`` (``too_large``, read
  no further). The name is reduced as Dash's upload reduces it
  (``sanitize_upload_name``) and must end in ``.yaml`` or ``.yml``
  (``invalid_name``); a built-in list's name is refused
  (``builtin_collision``); an existing file of the operator's without
  ``replace`` is ``exists`` with Dash's replace offer. The job (kind
  ``watchlist_import``) stages the file under ``<user watchlists>/.pending/``,
  validates it (``validate_and_parse``), states the entries without a
  taxonomy ID, copies it (``import_watchlist``) and switches it on through
  the watchlist service (``adopt_imported_list``). The staged file is
  removed on every end.
- ``POST /watchlist/verify`` ``{scope: "all" | "entries", entry_ids?,
  databases}``: a cancellable job (kind ``watchlist_verify``) that checks a
  COPY of the entries (``WatchlistService.verification_copy``; for scope
  ``all`` every entry, on and off, as Dash) with ``bulk_validate_entries``,
  reports its progress per entry and records the results in one
  ``apply_verification`` at the end. A cancel applies nothing. One at a time
  (``busy``).
- ``POST /watchlist/lookup`` ``{name, databases}``: a job (kind
  ``watchlist_lookup``) running ``taxonomy_api.lookup_species``; its
  candidates are read through ``GET /watchlist/lookups/{job_id}``, which
  only this machine may read (``require_local_lookup_read``).

A job's outcome, which ``GET /jobs/{id}`` serves to any page, names no path
and no lookup result, and an exception by its type only. Verification and
lookup pass the configuration service's ``offline_mode``, and their outcome
adds Dash's "offline mode: cached data only". No job holds the service's
operation lock or the state file's lock while it waits on the network: the
results are applied as one change at the end. Nothing here runs in the
hub's tick.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.jobs import (
    JobCancelled, JobFailed, JobManager, JobState)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.models.watchlist import (
    LookupResult, WatchlistJobRefusal, WatchlistJobStarted,
    WatchlistLookupRecord, WatchlistLookupResponse)
from nanometa_live.api.watchlist import BODY_NOT_UNDERSTOOD, _offline
from nanometa_live.api.write_guard import (
    require_local_lookup_read, require_write)
from nanometa_live.core.watchlist import service as ws
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.viewmodels import watchlist as vw

logger = logging.getLogger(__name__)

KIND_IMPORT = "watchlist_import"
KIND_VERIFY = "watchlist_verify"
KIND_LOOKUP = "watchlist_lookup"

#: The largest import body read, in bytes (5 MB).
MAX_IMPORT_BYTES = 5_242_880
#: The lookups whose results are kept (the oldest is dropped first).
LOOKUPS_KEPT = 50
#: How many of an invalid file's problems the outcome names.
PROBLEMS_SHOWN = 5
#: How many names of entries without a taxonomy ID the outcome names
#: (Dash's import result names five).
NO_TAXID_SHOWN = 5

TITLES = {
    "invalid": "Request not understood",
    "invalid_name": "Import refused",
    "too_large": "Import refused",
    "builtin_collision": "Import refused",
    # dash: app/tabs/watchlist_tab.py (_replace_offer_alert)
    "exists": "File already exists",
    # dash: app/tabs/watchlist_tab.py (apply_background_validation_results)
    "no_databases": "No databases selected",
    "unknown_entry": "Verification not started",
    "no_entries": "Verification not started",
    "busy": "Verification already running",
    "no_service": "Not started",
    "unexpected": "Not started",
}

# --- Refusals ---------------------------------------------------------------

REPLACE_NOT_UNDERSTOOD = ('The request could not be read: "replace" must be '
                          "true or false.")
VERIFY_NOT_UNDERSTOOD = (
    'The request could not be read: "scope" must be "all" or "entries", '
    '"entry_ids" a list of entry ids when the scope is "entries", and '
    '"databases" a list naming "ncbi" and/or "gtdb".')
LOOKUP_NOT_UNDERSTOOD = (
    'The request could not be read: "name" must be a species name and '
    '"databases" a list naming "ncbi" and/or "gtdb".')
#: dash: app/tabs/watchlist_tab.py (handle_upload)
INVALID_NAME = "'{name}' is not a usable watchlist file name."
INVALID_SUFFIX = ("'{name}' is not a usable watchlist file name: it must end "
                  "in .yaml or .yml.")
TOO_LARGE = ("The file is larger than 5 MB (5,242,880 bytes), so it was not "
             "imported.")
#: dash: app/tabs/watchlist_tab.py (_replace_offer_alert)
EXISTS = "File already exists. {message}"
#: dash: app/tabs/watchlist_tab.py (apply_background_validation_results)
NO_DATABASES_VERIFY = ("Tick NCBI and/or GTDB in the Databases section before "
                       "verifying.")
#: dash: app/tabs/watchlist_tab.py (lookup_species)
NO_DATABASES_LOOKUP = "Select at least one database (NCBI or GTDB)."
NO_ENTRIES = "The watchlist holds no entries to verify."
BUSY = ("A verification is already running. Wait for it to end, or cancel "
        "it, before starting another.")
UNEXPECTED = "The request could not be completed ({kind})."

# --- Outcomes (any page reads them: no path, no lookup result) -------------

#: dash: app/tabs/watchlist_tab.py (import_watchlist_worker progress)
IMPORT_VALIDATING = "Validating watchlist..."
IMPORT_ENTRIES = "Validating entries ({done}/{total})..."
IMPORT_TAXIDS = "Checking taxonomy IDs..."
IMPORT_SAVING = "Saving watchlist..."
IMPORT_ACTIVATING = "Activating..."
#: dash: app/tabs/watchlist_tab.py (_render_import_result)
IMPORTED = "{verb}: {name}. {count} pathogens added."
NO_TAXID = ("{count} {entries} no taxonomy ID: {names}. These are shown and "
            "counted but cannot match a Kraken2 report. Add taxid_ncbi (or "
            "db_taxid) to each, or resolve them with Verify Taxonomy IDs.")
INVALID_FILE = "Invalid watchlist file: {problems}"
IMPORT_FAILED = "Import failed: {reason}"
IMPORT_NOT_SAVED = "Import failed: the file could not be saved ({kind})."
IMPORT_NOT_ON = "{verb}: {name}, but it was not switched on: {sentence}"

#: dash: app/tabs/watchlist_tab.py (validate_entries progress)
VERIFYING = "Validating {current}/{total} ({apis})"
VERIFY_SAVING = "Saving {count} result{s}..."
#: dash: app/tabs/watchlist_tab.py (apply_background_validation_results)
VERIFIED = "Validated {validated} of {total} entries. {sentence} {detail}"
VERIFY_NOT_SAVED = ("Validated {validated} of {total} entries, but the results "
                    "were not saved: {sentence}")
VERIFY_FAILED = "The verification could not be completed ({kind})."
#: dash: app/tabs/watchlist_tab.py (apply_background_validation_results)
OFFLINE_DETAIL = "offline mode: cached data only"

#: dash: app/tabs/watchlist_tab.py (lookup_species progress)
LOOKING_UP = "Querying {sources}..."
FOUND = "Found in {sources}."
#: dash: app/layouts/watchlist_layout.py (create_api_lookup_result)
NOT_FOUND = "No results found in NCBI or GTDB."
LOOKUP_FAILED = "The lookup could not be completed ({kind})."
LOOKUP_QUEUED = "The lookup is waiting to start."
LOOKUP_RUNNING = "The lookup is running."
UNKNOWN_LOOKUP = ("This lookup is not known to the server. At most 50 lookups "
                  "are kept, and a restart of the server forgets every "
                  "lookup.")

_NOSNIFF = {"X-Content-Type-Options": "nosniff"}

Answer = Tuple[int, Any]


class _Refusal(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _refused(code: str, detail: str) -> Answer:
    return 409, WatchlistJobRefusal(code=code, title=TITLES[code],
                                    detail=detail)


def _apis(use_ncbi: bool, use_gtdb: bool) -> List[str]:
    return [api for api, on in (("NCBI", use_ncbi), ("GTDB", use_gtdb)) if on]


def api_detail(apis: List[str], offline: bool, failed: int = 0,
               api_failures: Optional[Dict[str, str]] = None) -> str:
    """Dash's detail line of a verification: the APIs asked, offline mode
    or the failed count, and why a host failed (a reason phrase, never an
    exception's text)."""
    detail = f"APIs: {', '.join(apis) if apis else 'none'}"
    if offline:
        detail += f" | {OFFLINE_DETAIL}"
    elif failed:
        detail += f" | {failed} failed"
    if api_failures:
        reasons = "; ".join(f"{host} {reason}"
                            for host, reason in api_failures.items())
        detail += f" | {reasons}"
    return detail


def _databases(body: Dict[str, Any], sentence: str) -> Tuple[bool, bool]:
    databases = body.get("databases")
    if not isinstance(databases, list) or not all(
            isinstance(d, str) for d in databases):
        raise _Refusal("invalid", sentence)
    chosen = {d.strip().lower() for d in databases}
    return "ncbi" in chosen, "gtdb" in chosen


def _replace_flag(text: Optional[str]) -> bool:
    value = (text or "").strip().lower()
    if value in ("", "false", "0", "no"):
        return False
    if value in ("true", "1", "yes"):
        return True
    raise _Refusal("invalid", REPLACE_NOT_UNDERSTOOD)


def _loader():
    from nanometa_live.core.watchlist.watchlist_loader import get_watchlist_loader
    return get_watchlist_loader()


# --------------------------------------------------------------------------- #
# The jobs
# --------------------------------------------------------------------------- #

def _problems_sentence(errors: List[str], name: str) -> str:
    shown = [vw.safe_problem(e, name).rstrip(".") for e in errors[:PROBLEMS_SHOWN]]
    text = "; ".join(shown) or "the file could not be read"
    if len(errors) > PROBLEMS_SHOWN:
        text += f"; and {len(errors) - PROBLEMS_SHOWN} more"
    return INVALID_FILE.format(problems=text + ".")


def _no_taxid_sentence(names: List[str]) -> Optional[str]:
    if not names:
        return None
    shown = ", ".join(names[:NO_TAXID_SHOWN])
    if len(names) > NO_TAXID_SHOWN:
        shown += f", and {len(names) - NO_TAXID_SHOWN} more"
    entries = "entry has" if len(names) == 1 else "entries have"
    return NO_TAXID.format(count=len(names), entries=entries, names=shown)


def import_job(dest_name: str, body: bytes, replace: bool
               ) -> Callable[[Callable[[str], None]], str]:
    """The job function of one import: stage, validate, copy, switch on.
    The staged file is removed on every end."""
    verb = "Replaced" if replace else "Imported"

    def run(report: Callable[[str], None]) -> str:
        loader = _loader()
        pending = Path(loader.user_watchlist_dir) / ".pending"
        staged = pending / f"api-{secrets.token_hex(6)}-{dest_name}"
        try:
            pending.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(body)
            report(IMPORT_VALIDATING)

            def entries(done: int, total: int) -> None:
                report(IMPORT_ENTRIES.format(done=done, total=total))

            valid, errors, parsed = loader.validate_and_parse(
                staged, progress_cb=entries)
            if not valid:
                raise JobFailed(_problems_sentence(list(errors), dest_name))
            report(IMPORT_TAXIDS)
            no_taxid = list(loader.entries_without_taxid(parsed) or [])
            report(IMPORT_SAVING)
            if not replace:
                collision = loader.classify_upload_collision(dest_name)
                if collision is not None:
                    raise JobFailed(IMPORT_FAILED.format(
                        reason=vw.safe_problem(collision[1], dest_name)))
            try:
                saved, message = loader.import_watchlist(
                    staged, destination="user", file_name=dest_name,
                    overwrite=replace, parsed=parsed)
            except OSError as exc:
                logger.warning("Watchlist import of %s failed: %s", dest_name, exc)
                raise JobFailed(IMPORT_NOT_SAVED.format(
                    kind=type(exc).__name__)) from None
            if not saved:
                raise JobFailed(IMPORT_FAILED.format(
                    reason=vw.safe_problem(message, dest_name)))
            report(IMPORT_ACTIVATING)
            parts = [IMPORTED.format(verb=verb, name=dest_name, count=len(
                (parsed or {}).get("pathogens") or []))]
            stated = _no_taxid_sentence(no_taxid)
            if stated:
                parts.append(stated)
            service = get_watchlist_service()
            if service is None:
                raise JobFailed(IMPORT_NOT_ON.format(
                    verb=verb, name=dest_name, sentence=ws.NO_SERVICE_SENTENCE))
            outcome = service.adopt_imported_list(
                Path(loader.user_watchlist_dir) / dest_name)
            if not outcome.ok:
                raise JobFailed(IMPORT_NOT_ON.format(
                    verb=verb, name=dest_name, sentence=outcome.sentence))
            return " ".join(parts)
        finally:
            try:
                staged.unlink(missing_ok=True)
            except OSError as exc:
                logger.warning("The staged watchlist upload could not be "
                               "removed: %s", exc)
    return run


def verify_job(entry_ids: Optional[List[str]], use_ncbi: bool, use_gtdb: bool,
               offline: bool) -> Callable[[Callable[[str], None]], str]:
    """The job function of one verification: check a copy of the entries,
    then record the results in one change. A cancel at any progress step,
    the last one before saving included, applies nothing."""
    apis = _apis(use_ncbi, use_gtdb)
    label = ", ".join(apis)

    def run(report: Callable[[str], None]) -> str:
        service = get_watchlist_service()
        if service is None:
            raise JobFailed(ws.NO_SERVICE_SENTENCE)
        try:
            copy, targets = service.verification_copy(entry_ids)
            total = len(targets)
            report(VERIFYING.format(current=0, total=total, apis=label))

            def progress(current: int, total_: int) -> None:
                report(VERIFYING.format(current=current, total=total_,
                                        apis=label))

            summary = copy.bulk_validate_entries(
                taxids=[key for key, _id in targets], use_ncbi=use_ncbi,
                use_gtdb=use_gtdb, progress_callback=progress,
                offline_mode=offline)
            checked = copy.get_all_entries()
            payloads = [{**checked[key].to_dict(), "entry_id": entry_id}
                        for key, entry_id in targets if key in checked]
        except (JobCancelled, JobFailed):
            raise
        except Exception as exc:
            vw.log_failure_once("A watchlist verification failed", exc)
            raise JobFailed(VERIFY_FAILED.format(
                kind=type(exc).__name__)) from None
        count = len(payloads)
        # The last chance to cancel: nothing has been recorded yet.
        report(VERIFY_SAVING.format(count=count, s="" if count == 1 else "s"))
        validated = int(summary.get("validated", 0))
        failed = int(summary.get("failed", 0))
        outcome = service.apply_verification(payloads)
        if not outcome.ok:
            raise JobFailed(VERIFY_NOT_SAVED.format(
                validated=validated, total=total, sentence=outcome.sentence))
        detail = api_detail(apis, offline, failed,
                            summary.get("api_failures") or {})
        return VERIFIED.format(validated=validated, total=total,
                               sentence=outcome.sentence, detail=detail)
    return run


@dataclass
class _Lookup:
    """One lookup as ``GET /watchlist/lookups/{job_id}`` serves it; written
    by its job when it ends."""
    name: str
    offline: bool
    state: Optional[JobState] = None
    sentence: Optional[str] = None
    candidates: List[LookupResult] = field(default_factory=list)
    record: Optional[WatchlistLookupRecord] = None


def lookup_answer(result: Dict[str, Any]) -> Tuple[
        List[LookupResult], WatchlistLookupRecord]:
    """The candidates and the Add-custom record of a ``lookup_species``
    result (Dash's ``api-lookup-result`` shape)."""
    candidates: List[LookupResult] = []
    ncbi_record = gtdb_record = None
    ncbi = result.get("ncbi_result")
    if ncbi:
        ncbi_record = {"taxid": int(ncbi.taxid), "sciname": ncbi.sciname or "",
                       "commonname": ncbi.commonname or "",
                       "rank": ncbi.rank or "", "ncbi_link": ncbi.ncbi_link or "",
                       "lineage": [str(t) for t in (ncbi.lineage or [])]}
        candidates.append(LookupResult(
            source="ncbi", taxid=int(ncbi.taxid), name=ncbi.sciname or "",
            rank=ncbi.rank or None, lineage=ncbi_record["lineage"],
            link=ncbi.ncbi_link or None))
    gtdb = result.get("gtdb_result")
    if gtdb:
        gtdb_record = {"species": gtdb.species or "",
                       "gtdb_taxonomy": gtdb.gtdb_taxonomy or "",
                       "gtdb_link": gtdb.gtdb_link or ""}
        candidates.append(LookupResult(
            source="gtdb", taxid=None, name=gtdb.species or "", rank=None,
            lineage=[p.strip() for p in (gtdb.gtdb_taxonomy or "").split(";")
                     if p.strip()],
            link=gtdb.gtdb_link or None))
    return candidates, WatchlistLookupRecord.model_validate(
        {"ncbi": ncbi_record, "gtdb": gtdb_record})


def lookup_job(held: _Lookup, use_ncbi: bool, use_gtdb: bool
               ) -> Callable[[Callable[[str], None]], str]:
    """The job function of one lookup; ``held`` receives its result."""
    apis = _apis(use_ncbi, use_gtdb)

    def run(report: Callable[[str], None]) -> str:
        report(LOOKING_UP.format(sources=" and ".join(apis)))
        try:
            from nanometa_live.core.taxonomy.taxonomy_api import lookup_species
            result = lookup_species(held.name, use_ncbi=use_ncbi,
                                    use_gtdb=use_gtdb,
                                    offline_mode=held.offline)
            candidates, record = lookup_answer(result or {})
        except Exception as exc:
            vw.log_failure_once("A watchlist lookup failed", exc)
            sentence = LOOKUP_FAILED.format(kind=type(exc).__name__)
            held.sentence = sentence    # before the state a reader tests
            held.state = "failed"
            raise JobFailed(sentence) from None
        found = [c.source.upper() for c in candidates]
        first = (FOUND.format(sources=" and ".join(found)) if found
                 else NOT_FOUND)
        sentence = f"{first} {api_detail(apis, held.offline)}"
        held.candidates, held.record = candidates, record
        held.sentence = sentence        # before the state a reader tests
        held.state = "done"
        return sentence
    return run


# --------------------------------------------------------------------------- #
# The routes' decisions
# --------------------------------------------------------------------------- #

class WatchlistJobs:
    """What the three job routes read and act on: the job manager, the
    configuration service (offline mode), the verification running (one
    at a time) and the lookups' results."""

    def __init__(self, config_service: ConfigService, jobs: JobManager) -> None:
        self.config_service = config_service
        self.jobs = jobs
        self._lock = threading.Lock()
        self._verify_job: Optional[str] = None
        self._lookups: "OrderedDict[str, _Lookup]" = OrderedDict()

    # --- import -----------------------------------------------------------

    def import_name(self, name: Optional[str], replace: Optional[str]
                    ) -> Tuple[str, bool]:
        """The file name of an import and whether it replaces a file of the
        operator's, or ``_Refusal``. Decided before the body is read."""
        flag = _replace_flag(replace)
        loader = _loader()
        dest = loader.sanitize_upload_name(name or "")
        if dest is None:
            raise _Refusal("invalid_name", INVALID_NAME.format(name=name or ""))
        if Path(dest).suffix.lower() not in (".yaml", ".yml"):
            raise _Refusal("invalid_name", INVALID_SUFFIX.format(name=dest))
        if get_watchlist_service() is None:
            raise _Refusal("no_service", ws.NO_SERVICE_SENTENCE)
        collision = loader.classify_upload_collision(dest)
        if collision is not None:
            kind, message = collision
            if kind == "builtin":
                raise _Refusal("builtin_collision", message)
            if not flag:
                raise _Refusal("exists", EXISTS.format(message=message))
        # A replace of a file that is not there is an import.
        return dest, bool(flag and collision is not None)

    def start_import(self, dest: str, replace: bool, body: bytes) -> Answer:
        job = self.jobs.submit(KIND_IMPORT, import_job(dest, body, replace))
        return 202, WatchlistJobStarted(job=job)

    # --- verify -----------------------------------------------------------

    def start_verify(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", BODY_NOT_UNDERSTOOD)
        scope = body.get("scope")
        if scope not in ("all", "entries"):
            raise _Refusal("invalid", VERIFY_NOT_UNDERSTOOD)
        entry_ids: Optional[List[str]] = None
        if scope == "entries":
            ids = body.get("entry_ids")
            if not isinstance(ids, list) or not ids or not all(
                    isinstance(i, str) for i in ids):
                raise _Refusal("invalid", VERIFY_NOT_UNDERSTOOD)
            entry_ids = list(ids)
        use_ncbi, use_gtdb = _databases(body, VERIFY_NOT_UNDERSTOOD)
        if not (use_ncbi or use_gtdb):
            raise _Refusal("no_databases", NO_DATABASES_VERIFY)
        service = get_watchlist_service()
        if service is None:
            raise _Refusal("no_service", ws.NO_SERVICE_SENTENCE)
        if entry_ids is not None:
            if not any(service.key_of(i) is not None for i in entry_ids):
                raise _Refusal("unknown_entry", ws.UNKNOWN_ENTRY_SENTENCE)
        elif not service.manager.get_all_entries():
            raise _Refusal("no_entries", NO_ENTRIES)
        offline = _offline(self.config_service)
        with self._lock:
            running = self._verify_job and self.jobs.get(self._verify_job)
            if running and running.state in ("queued", "running"):
                raise _Refusal("busy", BUSY)
            job = self.jobs.submit(
                KIND_VERIFY, verify_job(entry_ids, use_ncbi, use_gtdb, offline),
                cancellable=True)
            self._verify_job = job.id
        return 202, WatchlistJobStarted(job=job)

    # --- lookup -----------------------------------------------------------

    def start_lookup(self, body: Optional[Dict[str, Any]]) -> Answer:
        if body is None:
            raise _Refusal("invalid", BODY_NOT_UNDERSTOOD)
        name = body.get("name")
        if not isinstance(name, str) or not name.strip():
            raise _Refusal("invalid", LOOKUP_NOT_UNDERSTOOD)
        use_ncbi, use_gtdb = _databases(body, LOOKUP_NOT_UNDERSTOOD)
        if not (use_ncbi or use_gtdb):
            raise _Refusal("no_databases", NO_DATABASES_LOOKUP)
        held = _Lookup(name=name.strip(), offline=_offline(self.config_service))
        with self._lock:
            job = self.jobs.submit(KIND_LOOKUP, lookup_job(held, use_ncbi,
                                                           use_gtdb))
            self._lookups[job.id] = held
            while len(self._lookups) > LOOKUPS_KEPT:
                self._lookups.popitem(last=False)
        return 202, WatchlistJobStarted(job=job)

    def lookup(self, job_id: str) -> WatchlistLookupResponse:
        with self._lock:
            held = self._lookups.get(job_id)
        if held is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_LOOKUP,
                                headers=_NOSNIFF)
        view = self.jobs.get(job_id)
        if held.state is not None:
            state, sentence = held.state, held.sentence or ""
        elif view is not None and view.state in ("queued", "running"):
            state = view.state
            sentence = LOOKUP_QUEUED if state == "queued" else LOOKUP_RUNNING
        elif view is not None:
            state, sentence = view.state, view.outcome_text or ""
        else:
            state, sentence = "failed", UNKNOWN_LOOKUP
        return WatchlistLookupResponse(
            job_id=job_id, name=held.name, state=state, sentence=sentence,
            candidates=list(held.candidates), lookup=held.record,
            offline=held.offline)

    # --- the common answer ------------------------------------------------

    @staticmethod
    def answer(decide: Callable[[], Answer]) -> Answer:
        """Run ``decide`` and answer its refusal or an exception's type,
        never 500."""
        try:
            return decide()
        except _Refusal as refusal:
            return _refused(refusal.code, refusal.detail)
        except Exception as exc:
            vw.log_failure_once("A watchlist job route failed", exc)
            return _refused("unexpected",
                            UNEXPECTED.format(kind=type(exc).__name__))


def _json(answer: Answer) -> AsciiJSONResponse:
    code, model = answer
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


async def _capped_body(request: Request) -> Optional[bytes]:
    """The request body, or None when it is longer than
    ``MAX_IMPORT_BYTES``: refused from ``Content-Length`` before anything is
    read, and otherwise read no further than one chunk past the cap."""
    length = (request.headers.get("content-length") or "").strip()
    if length.isdigit() and int(length) > MAX_IMPORT_BYTES:
        return None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_IMPORT_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


_ANSWERS = {409: {"model": WatchlistJobRefusal,
                  "description": "No job was started; nothing was changed"},
            403: {"model": WriteRefusalView,
                  "description": "Refused by the write guard"}}

_DATABASES = {"type": "array",
              "items": {"type": "string", "enum": ["ncbi", "gtdb"]},
              "description": "The services to ask"}


def _json_body(properties: Dict[str, Any], description: str,
               required=()) -> Dict[str, Any]:
    """The documented JSON body; the route reads the body itself, so a body
    this schema would refuse is answered ``invalid``, never 422."""
    schema: Dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    return {"requestBody": {"required": False, "description": description,
                            "content": {"application/json": {"schema": schema}}}}


_YAML_BODY = {"requestBody": {
    "required": True,
    "description": "The watchlist file (v2.0 YAML), at most 5,242,880 bytes",
    "content": {"application/x-yaml": {"schema": {"type": "string"}}}}}


def add_watchlist_job_routes(router: APIRouter, config_service: ConfigService,
                             jobs: JobManager) -> None:
    """The import, verification and lookup routes and the lookup read."""
    routes = WatchlistJobs(config_service, jobs)
    write = [Depends(require_write)]

    @router.post("/watchlist/imports", status_code=202,
                 response_model=WatchlistJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_YAML_BODY)
    async def watchlist_import(request: Request, name: Optional[str] = None,
                               replace: Optional[str] = None) -> AsciiJSONResponse:
        """Import a watchlist file (the request body) under ``name`` into
        the operator's watchlist folder and switch it on. ``replace=true``
        replaces a file of the operator's of that name (the answer
        ``exists`` offers it); a built-in list's name is refused. Follow the
        job for the outcome."""
        checked: Dict[str, Any] = {}

        def check() -> Answer:
            checked["name"], checked["replace"] = routes.import_name(name, replace)
            return 0, None

        code, answer = await run_in_threadpool(routes.answer, check)
        if code:
            return _json((code, answer))
        body = await _capped_body(request)
        if body is None:
            return _json(_refused("too_large", TOO_LARGE))
        return _json(await run_in_threadpool(routes.answer, lambda: (
            routes.start_import(checked["name"], checked["replace"], body))))

    @router.post("/watchlist/verify", status_code=202,
                 response_model=WatchlistJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_json_body({
                     "scope": {"type": "string", "enum": ["all", "entries"],
                               "description": "Every entry (on and off), or "
                                              "the entries named"},
                     "entry_ids": {"type": "array", "items": {"type": "string"},
                                   "description": "The entries' stable ids, "
                                                  "for scope entries"},
                     "databases": _DATABASES},
                     "{scope, entry_ids?, databases}", ["scope", "databases"]))
    async def watchlist_verify(request: Request) -> AsciiJSONResponse:
        """Check the entries' taxonomy IDs and names against NCBI and/or
        GTDB (Verify Taxonomy IDs) as a cancellable job; the results are
        saved in one change when it ends, and a cancel saves nothing. One
        verification at a time."""
        body = read_body(await request.body())
        return _json(await run_in_threadpool(
            routes.answer, lambda: routes.start_verify(body)))

    @router.post("/watchlist/lookup", status_code=202,
                 response_model=WatchlistJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_json_body({
                     "name": {"type": "string", "description": "A species name"},
                     "databases": _DATABASES},
                     "{name, databases}", ["name", "databases"]))
    async def watchlist_lookup(request: Request) -> AsciiJSONResponse:
        """Look a species name up in NCBI and/or GTDB as a job; read the
        candidates from ``GET /watchlist/lookups/{job_id}``."""
        body = read_body(await request.body())
        return _json(await run_in_threadpool(
            routes.answer, lambda: routes.start_lookup(body)))

    @router.get("/watchlist/lookups/{job_id}",
                response_model=WatchlistLookupResponse,
                dependencies=[Depends(require_local_lookup_read)],
                responses={404: {"description": "No lookup with this id is "
                                                "held; `detail` is the sentence"},
                           403: {"model": WriteRefusalView,
                                 "description": "Read from another computer"}})
    def watchlist_lookup_result(job_id: str) -> AsciiJSONResponse:
        """A lookup's state, sentence and candidates, and the record ``POST
        /watchlist/custom`` takes as ``lookup``; this machine only."""
        return _json((200, routes.lookup(job_id)))
