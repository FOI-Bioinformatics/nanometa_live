"""Per-installation directory layout resolver for Nanometa Live.

Single source of truth for "where does Nanometa Live keep its state on
disk." Subsystems that previously hard-coded ``~/.nanometa/<subdir>``
construct a :class:`NanometaPaths` from the operator's config and read
the subdir as a property.

This module is a companion to ``path_utils``: ``path_utils`` canonicalises
operator-supplied path strings (Kraken2 DB, results dir, etc.); this
module resolves the implicit per-installation layout (configs, cache,
mappings, genomes, blast, logs).

Usage::

    paths = NanometaPaths.from_config(config)
    paths.ensure_dirs()
    last_session = paths.last_session_yaml
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


# The legacy default. Kept as a constant rather than scattered string
# literals so a future relocation (e.g. XDG_DATA_HOME) is a one-line
# change. Operators currently using ``~/.nanometa`` are unaffected.
DEFAULT_DATA_DIR = "~/.nanometa"


#: The folder name of a running app's background-callback cache under
#: ``NanometaPaths.cache``: ``run-<pid>-<unix time>``, one per app process
#: (``app.app._per_run_cache_dir``). The app sweeps the folders of
#: processes that no longer run, and a bundle export leaves them out. Group
#: 1 is the process id.
CALLBACK_CACHE_RE = re.compile(r"^run-(\d+)-\d+$")


def callback_cache_name(pid: int, started: int) -> str:
    """The callback-cache folder name of the app process ``pid`` started at
    ``started`` (unix seconds); it matches ``CALLBACK_CACHE_RE``."""
    return f"run-{int(pid)}-{int(started)}"


@dataclass(frozen=True)
class NanometaPaths:
    """Resolved directory layout, split across two scopes.

    Two roots, single source of truth:

    * ``data_dir`` -- per-installation GLOBAL state, shared across every
      analysis: the taxonomy ``cache``, downloaded ``genomes``/``blast``
      databases, ``logs``. Defaults to
      ``~/.nanometa`` and is moved with ``--data-dir``.
    * ``project_dir`` -- the operator's current analysis directory. PROJECT
      state lives in ``<project_dir>/.nanometa/`` (the ``project_state``
      root): the session ``configs`` (incl. ``last-session.yaml``), the
      ``watchlists`` selection + ``watchlist_toggle_state``, and the taxid
      ``mappings``. Different projects therefore do not clobber each other.

    Backward compatible: when ``project_dir`` is unset, the project-scoped
    properties fall back to ``data_dir`` (the pre-split layout), so callers
    and tests that never set a project keep working.

    Construct via :meth:`from_config` (preferred). The class is frozen so an
    instance can be threaded through callbacks without worrying about
    mutation.
    """

    data_dir: Path
    project_dir: Path | None = None

    @staticmethod
    def _norm(raw: object) -> Path:
        return Path(os.path.abspath(os.path.expanduser(str(raw))))

    @classmethod
    def from_config(cls, config: Mapping[str, object]) -> "NanometaPaths":
        """Build a resolver from the application config dict.

        Reads ``config["data_dir"]`` (global root) and
        ``config["project_dir"]`` (project root; ``None`` when empty, which
        collapses the project scope back onto ``data_dir``). Values are
        expanduser+abspath-normalised.

        Precedence for the data root is **config > environment > default**.
        The environment step matters because ``export_bundle`` falls back to
        this resolver for the bundle root and ``nanometa-prepare export``
        passes no explicit home: when this ignored ``NANOMETA_DATA_DIR`` and
        went straight to :data:`DEFAULT_DATA_DIR`, a run started with
        ``--data-dir`` exported ``~/.nanometa`` instead of the installation
        the operator had prepared -- while ``get_watchlists_dir_from_env``
        honoured the variable, so one bundle drew its watchlists and its root
        from different homes.
        """
        raw_data = config.get("data_dir") or get_data_dir_from_env()
        raw_project = config.get("project_dir") or ""
        project = cls._norm(raw_project) if str(raw_project).strip() else None
        return cls(cls._norm(raw_data), project)

    @classmethod
    def from_data_dir(cls, data_dir: str | os.PathLike[str]) -> "NanometaPaths":
        """Build a resolver from an explicit ``data_dir`` value.

        Use when the caller has the path but no full config dict (e.g.
        the CLI entry point, before the config has been merged). No project
        scope -- project-scoped properties fall back to ``data_dir``.
        """
        return cls(cls._norm(data_dir))

    # ---- project scope root --------------------------------------------
    @property
    def project_state(self) -> Path:
        """Root for project-local state (``<project_dir>/.nanometa``).

        Falls back to ``data_dir`` when no project is configured, so the
        project-scoped properties behave exactly as before the split."""
        if self.project_dir is not None:
            return self.project_dir / ".nanometa"
        return self.data_dir

    # ---- project-scoped subdirectories ---------------------------------
    @property
    def configs(self) -> Path:
        return self.project_state / "configs"

    @property
    def mappings(self) -> Path:
        return self.project_state / "mappings"

    @property
    def watchlists(self) -> Path:
        return self.project_state / "watchlists"

    @property
    def watchlist_toggle_state(self) -> Path:
        return self.project_state / "watchlist_toggle_state.yaml"

    @property
    def watchlist_state(self) -> Path:
        """The project's watchlist state file (plan 4d), written only by the
        watchlist service (``core/watchlist/service.py``)."""
        return self.project_state / "watchlist_state.yaml"

    @property
    def last_session_yaml(self) -> Path:
        return self.configs / "last-session.yaml"

    @property
    def results(self) -> Path:
        """Container for this project's run folders.

        ``<project_dir>/results`` when a project is set; otherwise the
        legacy ``~/nanometa_results`` so a project-less invocation keeps
        the pre-split default. Each run is a named subfolder (see
        :meth:`run_dir`)."""
        if self.project_dir is not None:
            return self.project_dir / "results"
        return Path(os.path.expanduser("~/nanometa_results"))

    def run_dir(self, run_name: str) -> Path:
        """Results folder for a single named run (``results/<run_name>``)."""
        return self.results / run_name

    # ---- global (per-installation) subdirectories ----------------------
    @property
    def cache(self) -> Path:
        """The installation's cache folder. Each running app keeps its
        background-callback cache in it, ``callback_cache_name(pid, ts)``."""
        return self.data_dir / "cache"

    @property
    def genomes(self) -> Path:
        return self.data_dir / "genomes"

    @property
    def blast(self) -> Path:
        return self.data_dir / "blast"

    @property
    def logs(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        """Create the standard subdirectories if they do not exist."""
        global_dirs = (
            self.data_dir,
            self.cache,
            self.genomes,
            self.blast,
            self.logs,
        )
        project_dirs = [
            self.configs,
            self.mappings,
            self.watchlists,
        ]
        # The results container is only auto-created for an explicit project
        # (avoid materialising ~/nanometa_results on a project-less run).
        if self.project_dir is not None:
            project_dirs.append(self.results)
        for p in (*global_dirs, *project_dirs):
            p.mkdir(parents=True, exist_ok=True)


# Module-level helper for non-config callers (e.g. module-import-time
# initialisation). The CLI entry point sets ``NANOMETA_DATA_DIR`` early
# so any import-time consumer reads the right path. Falls back to the
# legacy default when unset.
_DATA_DIR_ENV = "NANOMETA_DATA_DIR"
_PROJECT_DIR_ENV = "NANOMETA_PROJECT_DIR"


def get_data_dir_from_env() -> str:
    """Return the data_dir as resolved from the environment, or the default.

    Used by the offline taxonomy cache (which is a module-level singleton
    constructed before any config has been loaded). Most callers should
    use :meth:`NanometaPaths.from_config` instead.
    """
    return os.environ.get(_DATA_DIR_ENV) or os.path.expanduser(DEFAULT_DATA_DIR)


def resolve_data_dir(explicit: str | os.PathLike[str] | None) -> str:
    """Resolve the data root for a CLI entry point: flag > environment > default.

    Mirrors :meth:`NanometaPaths.from_config`'s config > environment > default,
    one level up: an explicit ``--data-dir`` wins, then ``NANOMETA_DATA_DIR``,
    then ``~/.nanometa``.

    The environment step is the part that was missing. Both GUI entry points
    only *wrote* ``NANOMETA_DATA_DIR`` (from the flag) and never read it, so a
    session started with the variable exported relocated ``nanometa-prepare``
    -- which resolves through :func:`get_data_dir_from_env` -- while the GUI
    silently kept writing to ``~/.nanometa``. Half the toolchain moving is
    worse than none of it moving, because the result looks isolated and is not.

    Returns an absolute path with ``~`` expanded and a leading ``//`` collapsed
    (POSIX preserves a doubled leading slash, which then renders oddly in the
    Storage Locations panel).
    """
    raw = explicit or get_data_dir_from_env() or DEFAULT_DATA_DIR
    resolved = os.path.abspath(os.path.expanduser(str(raw)))
    while resolved.startswith("//"):
        resolved = resolved[1:]
    return resolved


def set_data_dir_env(data_dir: str | os.PathLike[str]) -> None:
    """Set the ``NANOMETA_DATA_DIR`` env var so downstream singletons see it.

    Called once by the CLI entry point after ``--data-dir`` is parsed.
    """
    os.environ[_DATA_DIR_ENV] = str(data_dir)


DEFAULT_PROJECTS_ROOT = os.path.join("~", "nanometa-projects")


def project_name_slug(raw: str | None) -> str:
    """Reduce an operator-supplied label to a safe single folder name.

    Path separators and other awkward characters collapse to hyphens, so a
    name can never climb out of the projects root or nest unexpectedly.
    Anything that reduces to nothing becomes ``default``.
    """
    text = str(raw or "").strip().lower()
    kept = [c if (c.isalnum() or c in "-_") else "-" for c in text]
    slug = "".join(kept).strip("-_")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "default"


def resolve_project_dir(
    explicit: str | os.PathLike[str] | None,
    config: dict | None = None,
    config_path: str | os.PathLike[str] | None = None,
) -> str:
    """Resolve the project root: flag > environment > the configuration
    file's ``project_dir`` (only when it is the file's own folder, as an
    imported bundle's ``<home>/config.yaml`` names ``<home>``) >
    ``~/nanometa-projects/<name>``.

    The default used to be :func:`os.getcwd`, which meant launching from a
    clone wrote the run's results, taxid mappings, toggle state and operator
    watchlists *into the checkout*. Those paths are gitignored, so nothing was
    ever committed -- but ``git clean -x`` deletes them, ``git add -f`` commits
    them, and a project-local watchlist directory inside the repo is how four
    copies of one watchlist came to exist with no way to tell which was live.

    The name comes from what the operator already stated: the analysis name,
    else the config file's stem, else ``default``.
    """
    raw = explicit or get_project_dir_from_env() or _existing_project_in(config_path)
    if raw:
        return os.path.abspath(os.path.expanduser(str(raw)))

    name = (config or {}).get("analysis_name")
    if not name and config_path:
        name = os.path.splitext(os.path.basename(str(config_path)))[0]
    return os.path.abspath(
        os.path.join(os.path.expanduser(DEFAULT_PROJECTS_ROOT),
                     project_name_slug(name))
    )


def _existing_project_in(config_path: str | os.PathLike[str] | None) -> str | None:
    """The ``project_dir`` a configuration file names, when that is the
    file's own folder; else None.

    A deployment bundle's import writes ``<home>/config.yaml`` naming
    ``<home>`` as its project, where it restored the watchlist state (plan
    4d, Ruling H), so a launch with ``--config <home>/config.yaml`` reads
    it. Any other ``project_dir`` a file carries is not used: every
    GUI-saved preset and ``last-session.yaml`` carry the session's project,
    and booting on it would make two instances started from presets of one
    session share one project and state file. A file that cannot be read
    gives None; the configuration load that follows reports it.
    """
    if not config_path:
        return None
    try:
        import yaml

        with open(config_path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        named = data.get("project_dir") if isinstance(data, dict) else None
        if not isinstance(named, str) or not named.strip():
            return None
        folder = os.path.realpath(os.path.expanduser(named.strip()))
        own = os.path.realpath(os.path.dirname(os.path.abspath(config_path)))
    except Exception:  # noqa: BLE001 -- any unreadable file reads as "names none"
        return None
    return folder if folder == own else None


def get_project_dir_from_env() -> str | None:
    """Return the project_dir from the environment, or None if unset."""
    val = os.environ.get(_PROJECT_DIR_ENV)
    return val or None


def set_project_dir_env(project_dir: str | os.PathLike[str]) -> None:
    """Set ``NANOMETA_PROJECT_DIR`` so project-scoped singletons agree.

    Called once by the CLI entry point alongside :func:`set_data_dir_env`.
    Lets writer and reader of project-local artifacts (e.g. taxid mappings)
    meet at the same path even when constructed before a config is loaded.
    """
    os.environ[_PROJECT_DIR_ENV] = str(project_dir)


def get_watchlists_dir_from_env() -> str:
    """Resolve the operator watchlist directory from the environment.

    Project-local (``<project_dir>/.nanometa/watchlists``) when
    ``NANOMETA_PROJECT_DIR`` is set, else ``<data_dir>/watchlists``.
    Mirrors :pyattr:`NanometaPaths.watchlists`.

    This is the single answer to "where do uploaded watchlists live". The
    watchlist loader, the upload callback, and the bundle exporter all read
    it; when they each hard-coded ``~/.nanometa/watchlists`` instead, a run
    started with ``--data-dir`` or ``--project-dir`` put the GUI's uploads
    somewhere the exporter never looked, and the bundle silently shipped
    without them."""
    project = get_project_dir_from_env()
    if project:
        return os.path.join(
            os.path.abspath(os.path.expanduser(project)), ".nanometa", "watchlists"
        )
    return os.path.join(get_data_dir_from_env(), "watchlists")


def get_mappings_dir_from_env() -> str:
    """Resolve the taxid-mappings directory from the environment.

    Project-local (``<project_dir>/.nanometa/mappings``) when
    ``NANOMETA_PROJECT_DIR`` is set, else the legacy global
    ``<data_dir>/mappings``. Mirrors :pyattr:`NanometaPaths.mappings`."""
    project = get_project_dir_from_env()
    if project:
        return os.path.join(
            os.path.abspath(os.path.expanduser(project)), ".nanometa", "mappings"
        )
    return os.path.join(get_data_dir_from_env(), "mappings")
