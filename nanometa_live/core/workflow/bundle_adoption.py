"""One adoption of an imported bundle, for every place that imports one in
the app (plan 4f, decisions 9 and 16).

``BundleManager.import_bundle`` writes into the installation and returns its
result; what the RUNNING app then has to follow is done here, in the app's
process, by the ``/v2`` import job and by Dash's main-process finalize
alike, in this order:

1. offline mode on (``_init_offline_mode(True)``: the API clients and the
   genome manager singletons);
2. the bundle's watchlist becomes the live one (``adopt_state_file``);
3. the bundle's taxid mappings are copied into the session's project;
4. the imported configuration becomes the configuration service's
   (``adopt_import``; a refusal is stated);
5. the ``build_index`` and ``generate_mappings`` records "Imported from a
   bundle built on <date>." are written when the configuration was
   adopted and the bundle carried the configured database's mappings (no
   hash mismatch, and the session did not keep its own file of that
   name);
6. the process follows the preparation (``after_preparation``).

It never raises: a failed step is a ``danger`` note naming the exception's
type, and the later steps still run. Imports no pydantic and no ``api/``
module: Dash imports it.
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import (Any, Callable, Iterable, List, Literal, Mapping, Optional,
                    Tuple)

from nanometa_live.core.taxonomy import live_mappings
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_records import (
    PrepStage, make_record)
from nanometa_live.core.workflow.preparation_state import (
    PreparationBusy, preparation_lock, write_record)

logger = logging.getLogger(__name__)

#: The sentence of the records an import writes (decision 16).
IMPORTED_RECORD = "Imported from a bundle built on {date}."
#: The date of a bundle whose manifest names none.
UNKNOWN_DATE = "an unknown date"
#: The records were not written: another preparation holds the lock.
RECORDS_NOT_WRITTEN = (
    "The taxonomy index and taxid mapping records of this import were not "
    "written because another preparation is running; the imported files are "
    "in place.")
#: A step that raised.
STEP_FAILED = "{step} failed ({kind}); see the log."

Level = Literal["info", "warning", "danger"]
_LEVELS = ("info", "warning", "danger")


@dataclass(frozen=True)
class AdoptionNote:
    """One sentence of the adoption, with its level."""
    sentence: str
    level: Level


def _note(sentence: str, level: str) -> AdoptionNote:
    return AdoptionNote(sentence, level if level in _LEVELS else "warning")


def _attempt(notes: List[AdoptionNote], step: str, work: Callable[[], Any]) -> Any:
    """``work()``; an exception is logged and stated as a ``danger`` note."""
    try:
        return work()
    except Exception as exc:  # noqa: BLE001 -- the adoption never raises
        logger.warning("%s failed", step, exc_info=True)
        notes.append(AdoptionNote(
            STEP_FAILED.format(step=step, kind=type(exc).__name__), "danger"))
        return None


def adopt_imported_bundle(result: Mapping[str, Any], config_service, *,
                          holder: str, lock_held: bool = False
                          ) -> List[AdoptionNote]:
    """Make the running app follow an import that ``result`` describes.

    ``holder`` is who runs it (``v2``, ``dash``); the import records are
    written under the installation's preparation lock as that holder, or,
    with ``lock_held``, under the lock the caller already holds (the lock is
    a ``flock`` on a new descriptor and is not re-entrant). Returns the
    notes to state below the import's result; ``[]`` for a failed import.
    A successful import without a configuration (a bundle without
    ``config.yaml``) only switches offline mode on.
    """
    notes: List[AdoptionNote] = []
    if not result or not result.get("success"):
        return notes
    _attempt(notes, "Switching on offline mode", _offline_mode_on)
    imported = result.get("imported_config")
    if not imported:
        return notes
    kept: List[str] = []
    for step, adopt in (
            ("Adopting the bundle's watchlist", _adopt_bundle_watchlist),
            ("Copying the bundle's taxid mappings",
             lambda r: _adopt_bundle_mappings(r, kept_out=kept))):
        adopted = _attempt(notes, step, lambda adopt=adopt: adopt(result))
        if adopted is not None:
            notes.append(_note(*adopted))
    source = os.path.basename(str(result.get("config_path") or "")) or None
    changed = _attempt(notes, "Adopting the bundle's configuration",
                       lambda: config_service.adopt_import(imported, source))
    adopted_config = changed is not None and bool(getattr(changed, "ok", False))
    if changed is not None and not adopted_config:
        notes.append(_note(changed.refusal.message, changed.refusal.level))
    config = _attempt(notes, "Reading the configuration",
                      lambda: config_service.effective_config({}))
    if config is None:
        return notes
    # The records say the index and mappings came from this bundle: not
    # when the session's configuration was not replaced (its database may
    # be another), nor when the session kept its own mappings file.
    if adopted_config:
        recorded = _attempt(notes, "Writing the import records",
                            lambda: _import_records(result, config, holder,
                                                    lock_held, kept))
        if recorded is not None:
            notes.append(recorded)
    _attempt(notes, "Loading the imported taxid mappings",
             lambda: live_mappings.after_preparation(config))
    return notes


def _offline_mode_on() -> None:
    from nanometa_live.app.app import _init_offline_mode
    _init_offline_mode(True)


# -- the import records (decision 16) ------------------------------------------

def import_records_due(result: Mapping[str, Any], config: Mapping[str, Any],
                       mappings_dir: Path, kept: Iterable[str] = ()) -> bool:
    """Whether the import brought the index and mappings of the configured
    database: no hash mismatch, ``mappings_dir`` holds the configured
    database's ``<db_hash>_mappings.json``, and that file is not one the
    destination kept as its own (``kept``: the relative names of the files
    kept with other content, whose bundle copy went elsewhere)."""
    if result.get("db_hash_mismatch"):
        return False
    kraken_db = config.get("kraken_db")
    if not isinstance(kraken_db, str) or not os.path.isdir(kraken_db):
        return False
    name = f"{live_mappings.database_hash(kraken_db)}_mappings.json"
    if name in set(kept or ()):
        return False
    return (Path(mappings_dir) / name).is_file()


def record_imported_index(project_state: Path,
                          manifest: Mapping[str, Any]) -> None:
    """Write the ``build_index`` and ``generate_mappings`` records, level
    ``done``, "Imported from a bundle built on <date>." (the manifest's
    ``creation_date``). Their files are present, so "Not run" would be
    false. Raises ``OSError`` when the records file cannot be written."""
    date = manifest.get("creation_date") if isinstance(manifest, Mapping) else None
    sentence = IMPORTED_RECORD.format(
        date=date if isinstance(date, str) and date else UNKNOWN_DATE)
    for stage in (PrepStage.BUILD_INDEX, PrepStage.GENERATE_MAPPINGS):
        write_record(Path(project_state), make_record(stage, "done", sentence))


def _import_records(result: Mapping[str, Any], config: Mapping[str, Any],
                    holder: str, lock_held: bool,
                    kept: Iterable[str] = ()) -> Optional[AdoptionNote]:
    """The import records in the session's project, under the lock; a note
    when the lock is busy, else None."""
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    if not import_records_due(result, config,
                              Path(get_mappings_dir_from_env()), kept):
        return None
    paths = NanometaPaths.from_config(dict(config))
    manifest = result.get("manifest") or {}
    if lock_held:
        record_imported_index(paths.project_state, manifest)
        return None
    try:
        with preparation_lock(paths.data_dir, holder, IMPORT_WHAT):
            record_imported_index(paths.project_state, manifest)
    except PreparationBusy:
        return AdoptionNote(RECORDS_NOT_WRITTEN, "info")
    return None


# -- the watchlist and the mappings ----------------------------------------------

def _adopt_bundle_mappings(result: Mapping[str, Any],
                           kept_out: Optional[List[str]] = None
                           ) -> Optional[Tuple[str, str]]:
    """Copy the imported bundle's taxid mappings into this session's project.

    ``import_bundle`` restores the mappings and the database index in the
    imported configuration's project (``result["mappings_path"]``,
    ``<home>/.nanometa/mappings``); the session keeps its own project
    (``ConfigService.adopt_import``), whose mappings folder
    (``get_mappings_dir_from_env``) is the one this app reads. A file the
    session lacks is copied; a file it holds with other content is kept,
    because it may carry this machine's own verifications, and named. When
    the import restored into the session's own folder (after a relaunch with
    ``--config <home>/config.yaml``) the import's own lists
    (``mappings_copied``, ``mappings_kept``) are stated. After any copy the
    next polling tick loads the configured database's mappings again
    (``live_mappings.forget_loaded_mappings``). A failed copy is stated.

    Returns ``(sentence, level)``, or None when nothing was copied, kept or
    refused. The relative names of the files kept are appended to
    ``kept_out`` when it is given.
    """
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env
    from nanometa_live.core.workflow.bundle_manager import _BUNDLE_COPY_SUFFIX

    source = result.get("mappings_path")
    if not source or not Path(source).is_dir():
        return None
    source = Path(source)
    target = Path(get_mappings_dir_from_env())
    copied, kept, failed = [], [], []
    try:
        same = source.resolve() == target.resolve()
    except OSError:
        same = False
    if same:
        copied = list(result.get("mappings_copied") or [])
        kept = list(result.get("mappings_kept") or [])
        kept_where = f"beside {'it' if len(kept) == 1 else 'them'} with the suffix {_BUNDLE_COPY_SUFFIX}"
    else:
        kept_where = f"in {source}"
        copied, kept, failed = _copy_missing(source, target)
    if kept_out is not None:
        kept_out.extend(kept)
    if copied:
        live_mappings.forget_loaded_mappings()
    parts = []
    if copied:
        noun = "file was" if len(copied) == 1 else "files were"
        parts.append(f"{len(copied)} taxid mapping {noun} copied from the "
                     f"bundle to this session's project ({target}).")
    if kept:
        parts.append(
            f"This session's own {', '.join(kept)} "
            f"{'was' if len(kept) == 1 else 'were'} kept; the bundle's "
            f"{'copy is' if len(kept) == 1 else 'copies are'} {kept_where}.")
    if failed:
        parts.append(f"Not copied to {target}: {', '.join(failed)}.")
    if not parts:
        return None
    return " ".join(parts), ("warning" if kept or failed else "info")


def _copy_missing(source: Path, target: Path
                  ) -> Tuple[List[str], List[str], List[str]]:
    """Copy each file of ``source`` that ``target`` lacks; ``(copied, kept,
    failed)`` by relative name: a file ``target`` holds with other content
    is kept, a file that could not be copied is named with the error's
    type."""
    from nanometa_live.core.workflow.bundle_manager import _file_md5

    copied: List[str] = []
    kept: List[str] = []
    failed: List[str] = []
    try:
        for src_file in sorted(source.rglob("*")):
            if src_file.is_symlink() or not src_file.is_file():
                continue
            rel = src_file.relative_to(source).as_posix()
            dst_file = target / rel
            try:
                if dst_file.exists():
                    if (dst_file.stat().st_size != src_file.stat().st_size
                            or _file_md5(dst_file) != _file_md5(src_file)):
                        kept.append(rel)
                    continue
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
                copied.append(rel)
            except OSError as exc:
                failed.append(f"{rel} ({type(exc).__name__})")
    except OSError as exc:
        failed.append(f"{source} could not be read ({type(exc).__name__})")
    return copied, kept, failed


def _adopt_bundle_watchlist(result: Mapping[str, Any]) -> Optional[Tuple[str, str]]:
    """Make the imported bundle's watchlist the LIVE one.

    ``import_bundle`` restores the bundle's watchlist state file in the
    imported configuration's project (the import folder,
    ``result["watchlist_state_path"]``); the running session's watchlist
    service adopts it as one change (``adopt_state_file``): it is written to
    the session's own state file (its project), so a restart on that project
    keeps it, and loaded into the manager the verdict, readiness and Start
    read (2026-08-27 audit, GUI finding 5: without this the running app kept
    the pre-import watchlist until a restart).

    The bundle's own watchlist files are restored in the import folder's
    project only. When the session's operator watchlist folder is another
    one, they are not copied into it; the sentence says where they are and
    that a launch with ``--config <import folder>/config.yaml`` screens them
    (Ruling H of plan 4d).

    Returns ``(sentence, level)``, or None when the bundle carries no
    watchlist state (an older bundle: the live watchlist is left as it is).
    """
    from nanometa_live.core.utils.paths import get_watchlists_dir_from_env
    from nanometa_live.core.watchlist.service import (
        NO_SERVICE_SENTENCE,
        OK,
        get_watchlist_service,
    )

    path = result.get("watchlist_state_path")
    if not path:
        return None
    service = get_watchlist_service()
    if service is None:
        return NO_SERVICE_SENTENCE, "warning"
    outcome = service.adopt_state_file(Path(path))
    sentence = outcome.sentence
    level = "info" if outcome.ok and outcome.code == OK else "warning"
    names = result.get("operator_watchlists") or []
    folder = result.get("operator_watchlists_dir")
    if outcome.ok and names and folder:
        try:
            same = (Path(folder).resolve()
                    == Path(get_watchlists_dir_from_env()).resolve())
        except OSError:
            same = False
        if not same:
            plural = len(names) > 1
            config_path = result.get("config_path")
            launch = (f"--config {config_path}" if config_path
                      else f"--project {Path(folder).parent.parent}")
            sentence = (
                f"{sentence} The bundle's own watchlist file"
                f"{'s' if plural else ''} {', '.join(names)} "
                f"{'are' if plural else 'is'} in {folder}, not in this "
                f"session's project; {'they are' if plural else 'it is'} "
                f"screened after launching with {launch}.")
            level = "warning"
    return sentence, level
