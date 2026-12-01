"""Server-held copy of the active configuration.

Dash keeps the configuration in a browser Store. The API runs in the server
process and needs the same configuration to locate results, so the Dash
callback that resolves the results directory also writes it here. Two browser
tabs holding different configurations is a known limit of this phase: the
last one to write wins.

While a run is active the configuration follows the rule of the Dash
callback ``hydrate_app_config_from_live_run``: a stored configuration whose
results directory is the run's keeps its own settings (a mid-run Apply of
``negative_control_samples`` or ``min_reads_for_validation`` takes effect)
with the run's folders, ``RUNNING_RUN_PATH_KEYS``, taken from the launched
configuration; any other stored configuration is replaced by the launched
one.
"""

import logging
import threading
from typing import Any, Callable, Dict, Mapping, Optional

from nanometa_live.app.tabs.config_tab_helpers import RUNNING_RUN_PATH_KEYS
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint

logger = logging.getLogger(__name__)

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


class ActiveSession:
    def __init__(self, backend_manager, boot_config: Optional[Mapping[str, Any]] = None,
                 *, on_change: Optional[Callable[[], None]] = None):
        self._backend = backend_manager
        self._lock = threading.Lock()
        self._config: Dict[str, Any] = dict(boot_config) if boot_config else {}
        self._version = 0
        #: Called, outside the lock, each time the version moves (the server
        #: composition sets it to ``StateHub.wake``).
        self.on_change = on_change

    def set_config(self, config: Optional[Mapping[str, Any]]) -> None:
        """Store a copy of config; None and empty mappings are ignored."""
        if not config:
            return
        new = dict(config)
        with self._lock:
            changed = new != self._config
            if changed:
                self._config = new
                self._version += 1
        hook = self.on_change
        if changed and hook is not None:
            try:
                hook()
            except Exception:
                logger.exception("Session change hook failed")

    def adopt_launch(self, config: Mapping[str, Any]) -> None:
        """Hold the configuration a run was launched with (Correction R8).

        Called by ``POST /run/start`` once the backend accepted the start.
        The launched configuration carries the run's derived
        ``results_output_directory``; held here, the pages keep showing the
        run's folder after it ends, where the stored configuration (the last
        one a Dash tab wrote, or the boot one) could name another. A Dash
        launch reaches the same state through the tab's app-config, which
        the Dash callback that resolves the results folder writes here.
        """
        self.set_config(config)

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def effective_config(self, status: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """The stored config, reconciled with the launched run's while running.

        See ``running_run_config`` for the rule applied during a run.
        """
        if status is None:
            status = self._backend.get_status()
        with self._lock:
            stored = dict(self._config)
        if status and status.get("running"):
            launched = getattr(self._backend, "config", None)
            if launched and isinstance(launched, Mapping):
                return running_run_config(stored, launched)
        return stored

    def results_dir(self, status: Optional[Mapping[str, Any]] = None) -> str:
        config = self.effective_config(status)
        if not config:
            return ""
        return resolve_outdir_for_fingerprint(config) or ""


_active_session: Optional[ActiveSession] = None


def set_active_session(session: Optional[ActiveSession]) -> None:
    global _active_session
    _active_session = session


def get_active_session() -> Optional[ActiveSession]:
    return _active_session
