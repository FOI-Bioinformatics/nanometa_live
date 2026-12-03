"""The configuration service: the one configuration of the process.

The service holds one configuration dict and a version string
``"<boot id>-<n>"``. The boot id is 32 random bits per process and ``n``
rises with every change, so a version does not repeat in practice across a
restart, and a page that loaded the configuration before a restart is told
that it is stale.

The edit version (``edit_version``) is the version of the last change that
was not the offline switch. Offline mode is not a field of the form (Apply
ignores it; Reset and Load keep it), so the switch does not make a page's
draft stale: a draft is based on the edit version, and Apply, Reset and
Load accept any version of this process from the edit version to the
current one (final fix wave, F-I1).

Operations are serialised by an operation lock, which is held while an
operation reads the disk (folder and database checks, the
last-session.yaml write, the offline initialisation). The data lock is
held only to read or commit the dict and the version, so the readers
(``version``, ``config()``, ``held()``, ``effective_config()``) never wait
for disk I/O; a hung mount delays the next operation only. A change that
does not take the operation lock (``adopt_launch``) and lands while an
operation computes makes that operation stale at its commit (S-I2).

Every change goes through an operation that validates, persists where Dash
persisted (``last-session.yaml`` for Apply, Reset and the offline switch,
nothing else), moves the version and calls ``on_change`` once, outside the
lock (the server sets it to wake the hub and submit the configuration to
the readiness service). Operations that change the configuration on a
page's behalf take the version the page edited, and a version that is not
current is refused with the current configuration, changing nothing.

While a run is active the configuration is read through the rule of the
former session (``running_run_config``): a configuration whose results
folder is the run's keeps its own settings, so a mid-run change of the
negative controls or the minimum reads takes effect, with the run's
folders, ``RUNNING_RUN_PATH_KEYS``, taken from the launched configuration;
any other configuration is replaced by the launched one. An Apply, Reset or
Load during a run keeps all the run's folders (``RUNNING_RUN_PATH_KEYS``)
from the launched configuration, so the pages stay on the run's results and
the next Start continues the run's folder rather than moving silently to an
empty one (CLAUDE.md, round 5, RT4); other settings are kept. A changed run
name still moves the next run, because Start derives the folder from it, and
the Apply's notice names that folder.

This module imports no web framework: the Dash callbacks reach the service
through ``get_config_service`` (``app/utils/config_follow.py``), on the API
server and on the Werkzeug server alike (``install_config_service``).
"""

import datetime
import logging
import os
import re
import secrets
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from nanometa_live.app.tabs.config_tab_helpers import (
    RUNNING_RUN_PATH_KEYS,
    autosave_session_config,
    reset_preserving_session,
)
from nanometa_live.app.utils.outdir_resolution import (
    resolve_outdir_for_fingerprint,
    resolve_run_outdir,
)
from nanometa_live.viewmodels.configuration_apply import (
    FOLDERS_NOT_APPLIED,
    NEXT_RUN_FOLDER,
    ConfigRefusal,
    apply_notice,
    parse_config_values,
    parse_database_folder,
)
from nanometa_live.viewmodels.configuration_fields import STRIP_CHARS, is_valid_text

logger = logging.getLogger(__name__)

#: The name of the file Apply, Reset and the offline switch write, as a
#: preset name.
LAST_SESSION = "last-session"
#: The label the saved-configuration list gives it (Dash's
#: ``build_config_list_items``).
LAST_SESSION_LABEL = "Last Session (auto-saved)"
_LAST_SESSION_FILE = f"{LAST_SESSION}.yaml"

STALE_TITLE = "Not Applied"
STALE_MESSAGE = ("The configuration was changed elsewhere since this page "
                 "loaded it. Review the current values and apply again.")
RUN_ACTIVE_MESSAGE = "Another run's results can be opened once this run has ended."
FOLDER_MISSING_MESSAGE = "The selected folder does not exist."
OPEN_RESULTS_TITLE = "Could not open results"
NOT_FOUND_TITLE = "Not Found"
PRESET_NOT_FOUND = 'No saved configuration is named "{name}".'
PRESET_NAME_NOT_TEXT = "The configuration name must be text."
PRESET_NAME_DOTS = "The configuration name must contain a character other than a dot."
PRESET_NAME_RESERVED = ('"last-session" is the automatic save of the applied '
                        "configuration and cannot be used as a name.")
PRESET_NAME_MAX = 80
DATABASE_TITLE = "Database configured"
DATABASE_UPDATED = "Configuration updated: kraken_db -> {path}"
#: Added to the database notice during a run: the running analysis keeps the
#: database it was launched with.
DATABASE_NEXT_START = ("The running analysis keeps its database; this one is "
                       "used from the next Start.")
IMPORT_TITLE = "Configuration imported"
IMPORT_APPLIED = "The imported configuration is now the configuration of this session."
#: Characters a preset name may hold; any other becomes "_".
_PRESET_UNSAFE = re.compile(r"[^A-Za-z0-9 _.-]")
#: ``expected_version`` of the operations that are not based on a page's
#: copy of the configuration (the offline switch, Open Results).
_NO_VERSION = object()
#: The source a change leaves as it is (the fourth item a change may return).
_SAME_SOURCE = object()


class _PresetNotFound(Exception):
    """Raised inside an operation for a preset name that is not listed."""


@dataclass(frozen=True)
class ServiceResult:
    """The outcome of one operation.

    ``config`` and ``version`` are the service's after the operation (the
    current ones when it was refused). ``notice`` is (title, message,
    level), Dash's toast as data. ``stale`` is set when ``expected_version``
    was not current, ``not_found`` when a preset name is not listed;
    ``saved_path`` is the file a Save wrote. ``source_name`` names where
    the configuration came from (the boot file, a loaded preset; None: the
    defaults). ``edit_version`` is the edit version with ``version`` (None:
    the same as ``version``).
    """
    ok: bool
    config: Dict[str, Any]
    version: str
    notice: Optional[Tuple[str, str, str]] = None
    refusal: Optional[ConfigRefusal] = None
    stale: bool = False
    not_found: bool = False
    saved_path: Optional[str] = None
    source_name: Optional[str] = None
    edit_version: Optional[str] = None


def running_run_config(stored: Mapping[str, Any],
                       launched: Mapping[str, Any]) -> Dict[str, Any]:
    """The configuration that applies to a stored one while a run is active.

    The stored configuration with the launched run's path keys when both
    resolve to the run's results directory, otherwise the launched one.
    """
    live_dir = resolve_outdir_for_fingerprint(launched)
    if live_dir and resolve_outdir_for_fingerprint(stored) == live_dir:
        merged = dict(stored)
        merged.update({k: launched[k] for k in RUNNING_RUN_PATH_KEYS
                       if launched.get(k)})
        return merged
    return dict(launched)


def preset_name(text: Any) -> Tuple[Optional[str], Optional[str]]:
    """(the name a Save writes, None) or (None, the sentence refusing it).

    Blank text is Dash's default name, ``Config_<date>_<time>``. Every
    character outside ``[A-Za-z0-9 _.-]`` becomes "_", the name is cut to
    80 characters, leading dots and spaces are dropped (the listing does not
    show a hidden file) and one trailing ".yaml" is dropped. "last-session"
    in any case and a name of dots only are refused.
    """
    if not isinstance(text, str):
        return None, PRESET_NAME_NOT_TEXT
    name = text.strip(STRIP_CHARS) or (
        f"Config_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}")
    name = _PRESET_UNSAFE.sub("_", name)[:PRESET_NAME_MAX].strip(" ")
    if name.lower().endswith(".yaml"):
        name = name[:-len(".yaml")].rstrip(" ")
    if not name.strip(". "):
        return None, PRESET_NAME_DOTS
    name = name.lstrip(". ")
    if name.lower() == LAST_SESSION:
        return None, PRESET_NAME_RESERVED
    return name, None


def _default_configs_dir(config: Mapping[str, Any]) -> str:
    from nanometa_live.core.utils.paths import NanometaPaths
    return str(NanometaPaths.from_config(config).configs)


class ConfigService:
    """The one configuration of the process; see the module docstring."""

    def __init__(self, boot_config: Optional[Mapping[str, Any]], *, backend=None,
                 on_change: Optional[Callable[[], None]] = None,
                 configs_dir_for: Optional[Callable[[Mapping[str, Any]], str]] = None,
                 source_name: Optional[str] = None) -> None:
        self._backend = backend
        # The data lock: held only to read or commit the dict, the version
        # and the source, never across disk I/O. Not reentrant: nothing
        # under it calls back into the service, and ``on_change`` runs after
        # it is released.
        self._lock = threading.Lock()
        # The operation lock: one operation at a time, held across its disk
        # I/O; taken before the data lock, never under it.
        self._op_lock = threading.Lock()
        self._config: Dict[str, Any] = dict(boot_config) if boot_config else {}
        self._boot_id = secrets.token_hex(4)
        self._n = 0
        #: ``n`` of the last change that was not the offline switch.
        self._edit_n = 0
        #: Called once, outside the lock, each time the version moves.
        self.on_change = on_change
        self._configs_dir_for = configs_dir_for or _default_configs_dir
        self._logged: set = set()
        #: Where the configuration came from: the boot file's name, the
        #: loaded preset's, None for the defaults. Apply keeps it.
        self._source: Optional[str] = source_name

    # ------------------------------------------------------------------ #
    # Readers
    # ------------------------------------------------------------------ #

    @property
    def version(self) -> str:
        with self._lock:
            return self._version_locked()

    @property
    def edit_version(self) -> str:
        """The version of the last change other than the offline switch:
        the version a page's draft is based on (see the module docstring)."""
        with self._lock:
            return self._edit_version_locked()

    def versions(self) -> Tuple[str, str]:
        """(version, edit version), read together."""
        with self._lock:
            return self._version_locked(), self._edit_version_locked()

    def config(self) -> Dict[str, Any]:
        """A copy of the configuration (not reconciled with a running run)."""
        with self._lock:
            return dict(self._config)

    def effective_config(self, status: Optional[Mapping[str, Any]] = None
                         ) -> Dict[str, Any]:
        """The configuration, reconciled with the launched run's while one
        is active (``running_run_config``). Without ``status`` the backend's
        is read."""
        status = self._status() if status is None else status
        with self._lock:
            stored = dict(self._config)
        launched = self._launched()
        if status and status.get("running") and launched:
            return running_run_config(stored, launched)
        return stored

    def results_dir(self, status: Optional[Mapping[str, Any]] = None) -> str:
        """The results folder the pages show, or "" when none is named."""
        config = self.effective_config(status)
        if not config:
            return ""
        return resolve_outdir_for_fingerprint(config) or ""

    def backend_status(self) -> Dict[str, Any]:
        """The backend's status (an empty dict without a backend), as the
        effective configuration reads it."""
        return self._status()

    def held(self) -> Tuple[Dict[str, Any], str, Optional[str], str]:
        """A copy of the configuration, its version, its source name and
        its edit version, read together."""
        with self._lock:
            return (dict(self._config), self._version_locked(), self._source,
                    self._edit_version_locked())

    def presets(self) -> Tuple[Tuple[str, str], ...]:
        """(name, date) of each saved configuration, newest first. The name
        is the file's name without ".yaml"; "last-session" is the file
        Apply writes. The date is the file's modification time: no file is
        opened, so the listing costs one ``stat`` per preset and does not
        create the folder (it parsed every file before, about 15 ms each).
        A link and a hidden file are left out: Load and Delete refuse them
        (``_preset_path``). So is a name that is not valid UTF-8, which an
        answer could not carry."""
        found = []
        try:
            with os.scandir(self._configs_dir()) as entries:
                for entry in entries:
                    if (entry.name.endswith(".yaml") and not entry.name.startswith(".")
                            and is_valid_text(entry.name)
                            and entry.is_file(follow_symlinks=False)):
                        found.append((entry.stat(follow_symlinks=False).st_mtime,
                                      entry.name[:-len(".yaml")]))
        except FileNotFoundError:
            return ()
        except OSError as exc:
            self._log_once(f"Listing the saved configurations failed: "
                           f"{type(exc).__name__}: {exc}")
            return ()
        found.sort(key=lambda item: (-item[0], item[1]))
        return tuple((name, datetime.datetime.fromtimestamp(mtime).strftime(
            "%Y-%m-%d %H:%M:%S")) for mtime, name in found)

    def preset_exists(self, name: Any) -> bool:
        """Whether ``name`` is a listed saved configuration (no file is
        opened)."""
        return self.preset_file(name) is not None

    def preset_file(self, name: Any) -> Optional[str]:
        """The file of the listed saved configuration ``name``, or None (no
        file is opened)."""
        return self._preset_path(name, self.config())

    # ------------------------------------------------------------------ #
    # Operations that change the configuration
    # ------------------------------------------------------------------ #

    def apply(self, values: Mapping[str, Any], expected_version: str) -> ServiceResult:
        """Apply ``values`` (by configuration key, as text, a bool or a list
        of texts) with ``parse_config_values``; a folder is checked on disk
        only when ``values`` edits it. Persists to last-session.yaml."""
        def change(current, running):
            config, refusal = parse_config_values(
                values or {}, current, check_unedited_folders=False)
            if refusal is not None:
                return None, refusal, None
            kept = self._kept_folder_edits(values or {}, config, running)
            self._pin_run_folders(config, running)
            autosave_session_config(config, self._configs_dir_for(config))
            return config, None, self._apply_notice(config, running, kept)
        return self._change("apply", expected_version, change)

    def reset(self, expected_version: str) -> ServiceResult:
        """The defaults, keeping the session identity keys, with the derived
        results folder (C9), the folder Open Results is showing, or during a
        run the run's folders. Persists."""
        def change(current, running):
            from nanometa_live.core.config.config_loader import default_config
            from nanometa_live.core.utils.path_utils import normalise_config_paths
            config = reset_preserving_session(default_config(), current)
            config["results_output_directory"] = _viewed_folder(current) or \
                resolve_run_outdir(config)
            normalise_config_paths(config)
            self._pin_run_folders(config, running)
            autosave_session_config(config, self._configs_dir_for(config))
            return config, None, ("Configuration Reset",
                                  "All settings have been restored to defaults",
                                  "info"), None
        return self._change("reset", expected_version, change)

    def load_preset(self, name: Any, expected_version: str) -> ServiceResult:
        """The saved configuration ``name``, keeping the session identity
        keys (C5), with the derived results folder (the run's during a run).
        Not persisted, and offline mode does not change.

        Visualization-only mode follows Apply's rule (``_built``, final fix
        wave S-I1): a loaded configuration that names an input folder and a
        database leaves it, so Start comes back and the pages show the
        preset's folder; otherwise the folder Open Results is showing stays,
        as Reset keeps it."""
        def change(current, running):
            from nanometa_live.app.tabs.config_tab_helpers import SESSION_IDENTITY_KEYS
            from nanometa_live.core.config.config_loader import ConfigLoader
            path = self._preset_path(name, current)
            if path is None:
                raise _PresetNotFound(name)
            loaded = ConfigLoader(os.path.dirname(path)).load_config(path)
            config = dict(loaded)
            for key in SESSION_IDENTITY_KEYS:
                if key in current:
                    config[key] = current[key]
                else:
                    config.pop(key, None)
            viewed = _viewed_folder(current)
            if (config.get("visualization_only")
                    and config.get("nanopore_output_directory")
                    and config.get("kraken_db")):
                config["visualization_only"] = False
                viewed = None
            config["results_output_directory"] = viewed or resolve_run_outdir(config)
            self._pin_run_folders(config, running)
            return config, None, ("Configuration Loaded",
                                  f"Successfully loaded configuration: {name}",
                                  "success"), name
        return self._change("load", expected_version, change)

    def set_offline(self, flag: Any) -> ServiceResult:
        """Switch offline mode: initialise it once in this process and
        persist the flag in last-session.yaml without an Apply, as Dash's
        header switch did. A switch to the mode already held changes
        nothing."""
        offline = bool(flag)

        def change(current, _running):
            if bool(current.get("offline_mode", False)) == offline:
                return dict(current), None, None
            config = dict(current)
            config["offline_mode"] = offline
            try:
                from nanometa_live.app.app import _init_offline_mode
                _init_offline_mode(offline, config.get("genome_cache_dir"))
            except Exception as exc:
                self._log_once(f"Initialising offline mode failed: "
                               f"{type(exc).__name__}: {exc}")
            self._persist_offline(config, offline)
            return config, None, (
                "Offline mode " + ("enabled" if offline else "disabled"),
                ("Network calls are now disabled; using local caches only."
                 if offline else "Network calls are now allowed (NCBI/GTDB/GitHub)."),
                "info")
        return self._change("offline", _NO_VERSION, change)

    def view_folder(self, path: Any) -> ServiceResult:
        """Show the results in ``path`` (Open Results): every page follows
        it. Refused while a run is active (C13); not persisted."""
        def change(current, running):
            if running:
                return None, ConfigRefusal(title=OPEN_RESULTS_TITLE,
                                           message=RUN_ACTIVE_MESSAGE,
                                           level="warning", fields={}), None
            from nanometa_live.core.utils.path_utils import normalise_path
            folder = normalise_path(path) if isinstance(path, str) else ""
            if not folder or "\x00" in folder or not os.path.isdir(folder):
                return None, ConfigRefusal(title=OPEN_RESULTS_TITLE,
                                           message=FOLDER_MISSING_MESSAGE,
                                           level="danger", fields={}), None
            config = dict(current)
            config["results_output_directory"] = folder
            config["main_dir"] = folder
            config["visualization_only"] = True
            return config, None, ("Viewing results",
                                  f"Now displaying results from {folder}.", "success")
        return self._change("view_folder", _NO_VERSION, change)

    def use_database(self, path: Any) -> ServiceResult:
        """Point the configuration at a downloaded Kraken2 database (the
        Preparation tab's download): the folder is read and checked as an
        Apply that edits the database (``parse_database_folder``), written
        to ``kraken_db`` and ``external_kraken2_db``, and persisted to
        last-session.yaml, as the download did. Not based on a page's
        version; during a run the run's folders stay pinned."""
        def change(current, running):
            folder, refusal = parse_database_folder(path)
            if refusal is not None:
                return None, refusal, None
            config = dict(current)
            config["kraken_db"] = folder
            config["external_kraken2_db"] = folder
            self._pin_run_folders(config, running)
            autosave_session_config(config, self._configs_dir_for(config))
            message = DATABASE_UPDATED.format(path=folder)
            if running:
                message = f"{message}. {DATABASE_NEXT_START}"
            return config, None, (DATABASE_TITLE, message, "success")
        return self._change("use_database", _NO_VERSION, change)

    def adopt_import(self, config: Optional[Mapping[str, Any]],
                     source_name: Optional[str] = None) -> ServiceResult:
        """Hold the rebased configuration of an imported bundle (the
        Preparation tab's import), with its derived results folder, the
        run's folders during a run, and ``source_name`` as its source. Not
        persisted here: the import wrote the configuration file itself. The
        offline mode it sets is initialised by the caller, as before."""
        def change(_current, running):
            imported = dict(config or {})
            imported["results_output_directory"] = resolve_run_outdir(imported)
            self._pin_run_folders(imported, running)
            return imported, None, (IMPORT_TITLE, IMPORT_APPLIED, "success"), source_name
        return self._change("import", _NO_VERSION, change)

    def adopt_launch(self, config: Optional[Mapping[str, Any]]) -> None:
        """Hold the configuration a run was launched with (Correction R8,
        plan 4a): with its derived folder, the pages keep showing the run's
        results after it ends. None and an empty mapping are ignored."""
        self._replace(config)

    def adopt_launch_if_taken(self, backend, transition_id: Any,
                              config: Optional[Mapping[str, Any]]) -> None:
        """``adopt_launch`` when the backend took ``config`` for the start
        ``transition_id`` (its outcome's ``config_taken``); a start refused
        because a run became active leaves the configuration as it is. Dash's
        Start and the API's ``POST /run/start`` call it after a launch."""
        try:
            outcome = backend.transition_outcome(transition_id) or {}
            if outcome.get("config_taken"):
                self.adopt_launch(config)
        except Exception as exc:
            self._log_once(f"Adopting the launched configuration failed: "
                           f"{type(exc).__name__}: {exc}", exc)

    # ------------------------------------------------------------------ #
    # Operations on saved configurations (the configuration is unchanged)
    # ------------------------------------------------------------------ #

    def save_preset(self, name: Any) -> ServiceResult:
        """Save the applied configuration as ``name`` in the configurations
        folder, where Load lists it (C6). The live configuration, its run
        name and its folder are not changed; the version does not move."""
        with self._lock:
            current = dict(self._config)
            version = self._version_locked()
            source = self._source
        stem, sentence = preset_name(name)
        if sentence is not None:
            return self._refused(current, version, source, ConfigRefusal(
                title="Error", message=sentence, level="danger", fields={}))
        try:
            from nanometa_live.core.config.config_loader import ConfigLoader
            path = ConfigLoader(self._configs_dir_for(current)).save_config(
                dict(current), f"{stem}.yaml")
        except Exception as exc:
            return self._refused(current, version, source, self._unexpected(
                "save", exc, "Failed to save configuration"))
        return ServiceResult(ok=True, config=current, version=version,
                             notice=("Configuration Saved",
                                     f"Successfully saved configuration as: {stem}",
                                     "success"),
                             saved_path=path, source_name=source)

    def delete_preset(self, name: Any) -> ServiceResult:
        """Delete the saved configuration ``name``. "last-session" cannot be
        deleted; a name that is not listed is not found."""
        with self._lock:
            current = dict(self._config)
            version = self._version_locked()
            source = self._source
        if name == LAST_SESSION:
            return self._refused(current, version, source, ConfigRefusal(
                title="Cannot Delete",
                message="The auto-save configuration cannot be deleted.",
                level="warning", fields={}))
        path = self._preset_path(name, current)
        if path is None:
            return self._refused(current, version, source, _not_found(name),
                                 not_found=True)
        try:
            from nanometa_live.core.config.config_loader import ConfigLoader
            deleted = ConfigLoader(os.path.dirname(path)).delete_config(path)
        except Exception as exc:
            return self._refused(current, version, source, self._unexpected(
                "delete", exc, "Failed to delete configuration"))
        if not deleted:
            return self._refused(current, version, source, ConfigRefusal(
                title="Error", message=f"Failed to delete configuration: {name}",
                level="danger", fields={}))
        return ServiceResult(ok=True, config=current, version=version,
                             notice=("Configuration Deleted", f"Deleted: {name}", "info"),
                             source_name=source)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    def _version_locked(self) -> str:
        return f"{self._boot_id}-{self._n}"

    def _edit_version_locked(self) -> str:
        return f"{self._boot_id}-{self._edit_n}"

    def _status(self) -> Dict[str, Any]:
        if self._backend is None:
            return {}
        return dict(self._backend.get_status() or {})

    def _launched(self) -> Optional[Mapping[str, Any]]:
        launched = getattr(self._backend, "config", None) if self._backend else None
        return launched if launched and isinstance(launched, Mapping) else None

    def _configs_dir(self) -> str:
        with self._lock:
            current = dict(self._config)
        return self._configs_dir_for(current)

    def _pin_run_folders(self, config: Dict[str, Any], running: bool) -> None:
        """During a run, every ``RUNNING_RUN_PATH_KEYS`` value the launched
        configuration holds (an empty override included) replaces the given
        one. They are read from the backend's launched configuration, never
        from a copy the service or a page holds."""
        launched = self._launched()
        if not (running and launched):
            return
        for key in RUNNING_RUN_PATH_KEYS:
            if key in launched:
                config[key] = launched[key]

    def _kept_folder_edits(self, values: Mapping[str, Any],
                           config: Mapping[str, Any], running: bool) -> bool:
        """True when, during a run, ``values`` changed a folder the running
        analysis keeps (compared as normalised paths), so the pin discards
        it. A page that sends the run's own folders changed nothing."""
        launched = self._launched()
        if not (running and launched):
            return False
        return any(key in values and key in launched
                   and _path_text(config.get(key)) != _path_text(launched[key])
                   for key in _KEPT_FOLDER_FIELDS)

    def _apply_notice(self, config: Mapping[str, Any], running: bool,
                      kept_folders: bool = False) -> Tuple[str, str, str]:
        """``apply_notice``; during a run it also says that a changed folder
        was not applied, and names the folder the next Start writes to when
        the launched configuration names its folder and that is another
        one (normalised paths)."""
        title, message, level = apply_notice(config, pinned=running)
        launched = self._launched()
        if running and launched:
            if kept_folders:
                message = f"{message} {FOLDERS_NOT_APPLIED}"
            following = resolve_run_outdir(config)
            if following and _same_path(
                    following, launched.get("results_output_directory")) is False:
                message = f"{message} {NEXT_RUN_FOLDER.format(folder=following)}"
        return title, message, level

    def _preset_path(self, name: Any, current: Mapping[str, Any]) -> Optional[str]:
        """The file of the saved configuration ``name``, found among the
        folder's file names (no file is opened), or None."""
        if not isinstance(name, str) or not name:
            return None
        folder = self._configs_dir_for(current)
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if (entry.name == f"{name}.yaml" and not entry.name.startswith(".")
                            and entry.is_file(follow_symlinks=False)):
                        return entry.path
        except OSError:
            return None
        return None

    def _persist_offline(self, config: Mapping[str, Any], offline: bool) -> None:
        """Merge the flag into last-session.yaml, as Dash's switch did."""
        try:
            from nanometa_live.core.config.config_loader import ConfigLoader
            folder = self._configs_dir_for(config)
            loader = ConfigLoader(folder)
            session_path = os.path.join(folder, _LAST_SESSION_FILE)
            existing: Dict[str, Any] = {}
            if os.path.exists(session_path):
                try:
                    existing = loader.load_config(session_path)
                except Exception as exc:
                    logger.debug("Could not load %s (%s); starting fresh",
                                 session_path, exc)
            existing["offline_mode"] = offline
            loader.save_config(existing, _LAST_SESSION_FILE)
        except Exception as exc:
            self._log_once(f"Persisting offline mode failed: {type(exc).__name__}: {exc}")

    def _change(self, operation: str, expected_version: Any,
                change: Callable) -> ServiceResult:
        """Run ``change(current, running)`` under the operation lock and hold
        what it returns: (config or None, refusal or None, notice or None),
        with a fourth item, the new source name, when the change names one.

        The version is checked first unless ``expected_version`` is
        ``_NO_VERSION`` (``_accepts``: anything but a version of this
        process from the edit version to the current one is answered as
        stale), and again at the commit: a version moved meanwhile by a
        change outside the operation lock makes the operation stale.
        ``change`` runs without the data lock, so readers do not wait for
        its disk I/O."""
        status = self._status()
        running = bool(status.get("running") or status.get("starting"))
        changed = False
        with self._op_lock:
            with self._lock:
                current = dict(self._config)
                version = self._version_locked()
                source = self._source
                if expected_version is not _NO_VERSION and not self._accepts(
                        expected_version):
                    return self._stale_locked()
            try:
                answer = change(current, running)
            except _PresetNotFound as missing:
                return self._refused(current, version, source,
                                     _not_found(missing.args[0]), not_found=True)
            except Exception as exc:
                answer = (None, self._unexpected(
                    operation, exc, "The configuration could not be changed"), None)
            config, refusal, notice = answer[:3]
            new_source = answer[3] if len(answer) > 3 else _SAME_SOURCE
            if refusal is not None:
                return self._refused(current, version, source, refusal)
            with self._lock:
                if self._version_locked() != version:
                    return self._stale_locked()
                if new_source is not _SAME_SOURCE:
                    self._source = new_source
                # A Load of a configuration equal to the held one still
                # names a new source, which every page states: the version
                # moves.
                if config != self._config or self._source != source:
                    offline_only = (
                        self._source == source
                        and _without_offline(config) == _without_offline(self._config))
                    self._config = config
                    self._n += 1
                    if not offline_only:
                        self._edit_n = self._n
                    changed = True
                result = ServiceResult(ok=True, config=dict(self._config),
                                       version=self._version_locked(), notice=notice,
                                       source_name=self._source,
                                       edit_version=self._edit_version_locked())
        if changed:
            self._notify()
        return result

    def _accepts(self, expected_version: Any) -> bool:
        """Whether a page's ``expected_version`` is current for a change: a
        version of this process from the edit version to the current one.
        Under the data lock."""
        if not isinstance(expected_version, str):
            return False
        boot, _, n = expected_version.rpartition("-")
        if boot != self._boot_id or not n.isascii() or not n.isdigit():
            return False
        return self._edit_n <= int(n) <= self._n

    def _stale_locked(self) -> ServiceResult:
        """The stale answer: the current configuration and the stale
        sentence. Under the data lock."""
        return ServiceResult(ok=False, config=dict(self._config),
                             version=self._version_locked(),
                             refusal=ConfigRefusal(title=STALE_TITLE,
                                                   message=STALE_MESSAGE,
                                                   level="warning", fields={}),
                             stale=True, source_name=self._source,
                             edit_version=self._edit_version_locked())

    def _replace(self, config: Optional[Mapping[str, Any]]) -> None:
        if not config:
            return
        new = dict(config)
        with self._lock:
            changed = new != self._config
            if changed:
                self._config = new
                self._n += 1
                self._edit_n = self._n
        if changed:
            self._notify()

    def _notify(self) -> None:
        hook = self.on_change
        if hook is None:
            return
        try:
            hook()
        except Exception:
            logger.exception("Configuration change hook failed")

    @staticmethod
    def _refused(config, version, source, refusal: ConfigRefusal,
                 not_found: bool = False) -> ServiceResult:
        return ServiceResult(ok=False, config=dict(config), version=version,
                             refusal=refusal, not_found=not_found,
                             source_name=source)

    def _unexpected(self, operation: str, exc: Exception, lead: str) -> ConfigRefusal:
        """A refusal naming the exception's type only; the message with its
        text is logged once."""
        self._log_once(f"Configuration {operation} failed: {type(exc).__name__}: {exc}",
                       exc)
        return ConfigRefusal(title="Error", message=f"{lead}: {type(exc).__name__}.",
                             level="danger", fields={})

    def _log_once(self, message: str, exc: Optional[BaseException] = None) -> None:
        if message in self._logged:
            return
        self._logged.add(message)
        logger.error(message, exc_info=exc)


#: The folder fields a running analysis keeps (``RUNNING_RUN_PATH_KEYS``
#: without the computed folder, which no field edits).
_KEPT_FOLDER_FIELDS = ("nanopore_output_directory", "results_dir_override")


def _path_text(value: Any) -> str:
    """A folder value as a normalised path; "" for no text."""
    from nanometa_live.core.utils.path_utils import normalise_path
    return normalise_path(value) if isinstance(value, str) else ""


def _same_path(a: Any, b: Any) -> Optional[bool]:
    """Whether two folder values name the same path once normalised; None
    when ``b`` names none (nothing to compare with)."""
    other = _path_text(b)
    if not other:
        return None
    return _path_text(a) == other


def _without_offline(config: Mapping[str, Any]) -> Dict[str, Any]:
    """``config`` without its offline flag (what the offline switch
    changes)."""
    return {k: v for k, v in config.items() if k != "offline_mode"}


def _viewed_folder(config: Mapping[str, Any]) -> Optional[str]:
    """The folder Open Results is showing (visualization-only, with
    ``main_dir`` driving the pages), which Reset keeps; else None."""
    main_dir = config.get("main_dir")
    if (config.get("visualization_only") and main_dir
            and resolve_outdir_for_fingerprint(config) == main_dir):
        return main_dir
    return None


def _not_found(name: Any) -> ConfigRefusal:
    return ConfigRefusal(title=NOT_FOUND_TITLE,
                         message=PRESET_NOT_FOUND.format(name=name),
                         level="warning", fields={})


_config_service: Optional[ConfigService] = None


def set_config_service(service: Optional[ConfigService]) -> None:
    """Register the process's service (the server composition does)."""
    global _config_service
    _config_service = service


def get_config_service() -> Optional[ConfigService]:
    """The process's service, or None before the server composition made it
    (both servers make one: ``install_config_service``)."""
    return _config_service


def install_config_service(config: Optional[Mapping[str, Any]], *, backend=None,
                           source_name: Optional[str] = None) -> ConfigService:
    """Make the process's service from the boot configuration and register
    it. The API server (``api/server.py``) and the Werkzeug server
    (``app/__main__._run_server``) both call it, so the Dash callbacks have
    the service on either."""
    service = ConfigService(config, backend=backend, source_name=source_name)
    set_config_service(service)
    return service
