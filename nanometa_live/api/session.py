"""Server-held copy of the active configuration.

Dash keeps the configuration in a browser Store. The API runs in the server
process and needs the same configuration to locate results, so the Dash
callback that resolves the results directory also writes it here. Two browser
tabs holding different configurations is a known limit of this phase: the
last one to write wins.
"""

import threading
from typing import Any, Dict, Mapping, Optional

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint


class ActiveSession:
    def __init__(self, backend_manager, boot_config: Optional[Mapping[str, Any]] = None):
        self._backend = backend_manager
        self._lock = threading.Lock()
        self._config: Dict[str, Any] = dict(boot_config) if boot_config else {}
        self._version = 0

    def set_config(self, config: Optional[Mapping[str, Any]]) -> None:
        """Store a copy of config; None and empty mappings are ignored."""
        if not config:
            return
        new = dict(config)
        with self._lock:
            if new != self._config:
                self._config = new
                self._version += 1

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def effective_config(self, status: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """The launched run's config while running, else the stored config."""
        if status is None:
            status = self._backend.get_status()
        if status and status.get("running"):
            launched = getattr(self._backend, "config", None)
            if launched:
                return dict(launched)
        with self._lock:
            return dict(self._config)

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
