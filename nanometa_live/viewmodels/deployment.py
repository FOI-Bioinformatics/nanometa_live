"""The Deployment page (plan 4f, Task 6; design decisions 7, 8, 11, 14, 15).

``gather_deployment`` decides what the ``/v2`` page states before any
action:

- the three containerization engines in Dash's order, each with whether
  its tool is found on this machine, its label, the platform sentence of
  Dash's banner for this machine, and whether the conda pre-warm and the
  image platform apply to it;
- the image platforms of the target-platform choice;
- the export or import that holds the installation's preparation lock
  (``current_holder``; a preparation of another kind is not one of the
  page's and is stated only by the busy refusal of a write);
- an import that stopped partway (the marker of decision 15), by the
  bundle's file name;
- why an import is refused now (decision 14) and, while an analysis
  starts or runs, the note that an export's child processes compete with
  it;
- offline mode.

Readable from another computer: no field names a server path. The view
never raises: a failure is its ``error`` state naming the exception's
type, logged once. It takes no lock.

``deployment_defaults`` holds paths of this machine (the export folder, the
Kraken2 database) and ``estimate`` a size of this installation: their
routes are this machine's only.

``estimate`` is ``estimate_bundle_size`` memoised on the data folder's real
path, the engine, the pre-warm choice, the pipeline source and the stamps
(mtime_ns, size) of the genome, BLAST, mappings and conda cache folders: a
genome added or removed moves its folder's mtime. At most
``ESTIMATE_MEMO_MAX`` entries, least recently used evicted first; a failed
estimate is not kept. Both reset paths call ``clear_estimate_memo``.

Plain dataclasses and functions; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

import logging
import os
import platform
import shutil
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import bundle_import_marker as marker
from nanometa_live.core.workflow import preparation_state
from nanometa_live.viewmodels import deployment_texts as texts
from nanometa_live.viewmodels.preparation import log_failure_once, offline_mode

logger = logging.getLogger(__name__)

__all__ = ["gather_deployment", "error_deployment_view", "deployment_defaults",
           "estimate", "clear_estimate_memo", "engine_availability",
           "normalise_estimate_query",
           "view_dict"]

#: At most this many estimates are kept.
ESTIMATE_MEMO_MAX = 8


@dataclass(frozen=True)
class EngineView:
    """One containerization engine: whether its tool is found here, its
    label, the platform sentence (``platform_lead`` is its first words,
    which Dash shows in bold) and the options that apply to it."""
    engine: str
    label: str
    available: bool
    platform_lead: str
    platform_sentence: str
    pre_warm_applies: bool
    target_platform_applies: bool


@dataclass(frozen=True)
class TargetPlatformView:
    value: str
    label: str


@dataclass(frozen=True)
class DeploymentRunningView:
    """The export or import that holds the preparation lock."""
    holder: str
    what: str
    sentence: str


@dataclass(frozen=True)
class InterruptedImportView:
    """An import that stopped partway: the bundle's file name, the start
    time as the marker holds it, who started it, and the sentence."""
    bundle: str
    started_at: str
    holder: str
    sentence: str


@dataclass(frozen=True)
class DeploymentView:
    state: str
    message: Optional[str]
    engines: List[EngineView]
    target_platforms: List[TargetPlatformView]
    running: Optional[DeploymentRunningView]
    interrupted: Optional[InterruptedImportView]
    import_refused: Optional[str]
    export_during_run: Optional[str]
    offline: bool


@dataclass(frozen=True)
class DeploymentDefaults:
    """The export folder, the bundle's file name and the Kraken2 database
    the page starts from (decision 7). Paths of this machine."""
    folder: str
    filename: str
    kraken_db: str


@dataclass(frozen=True)
class EstimateView:
    """The estimated size of a bundle for the chosen options; ``bytes`` is
    None when it could not be estimated, and ``text`` says why."""
    bytes: Optional[int]
    text: str


def view_dict(view: Any) -> Dict[str, Any]:
    """``asdict`` of a view, for the response models and the tests."""
    return asdict(view)


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def engine_availability() -> Tuple[bool, bool, bool]:
    """``(conda, docker, apptainer)``: whether each engine's tool is found
    on this machine. Conda always is (the application runs in a conda
    environment); Docker and Apptainer by their command on PATH."""
    docker = shutil.which("docker") is not None
    apptainer = (shutil.which("apptainer") is not None
                 or shutil.which("singularity") is not None)
    return True, docker, apptainer


def error_deployment_view(message: str, *, offline: bool = False
                          ) -> DeploymentView:
    return DeploymentView(
        state="error", message=message, engines=[], target_platforms=[],
        running=None, interrupted=None, import_refused=None,
        export_during_run=None, offline=offline)


def gather_deployment(*, config: Mapping[str, Any],
                      status: Optional[Mapping[str, Any]]) -> DeploymentView:
    """The Deployment page for ``config`` while the backend reports
    ``status``. Never raises."""
    offline = offline_mode(config or {})
    try:
        return _gather(config or {}, status or {}, offline)
    except Exception as exc:  # a state the page can describe
        log_failure_once("The deployment view could not be built", exc)
        return error_deployment_view(
            texts.READ_FAILED.format(kind=type(exc).__name__),
            offline=offline)


def _gather(config: Mapping[str, Any], status: Mapping[str, Any],
            offline: bool) -> DeploymentView:
    data_dir = NanometaPaths.from_config(config).data_dir
    return DeploymentView(
        state="ok", message=None, engines=_engines(),
        target_platforms=[TargetPlatformView(value=value, label=label)
                          for value, label in texts.TARGET_PLATFORMS],
        running=_running(data_dir), interrupted=_interrupted(data_dir),
        import_refused=texts.import_refusal(status, data_dir),
        export_during_run=texts.export_during_run(status), offline=offline)


def _engines() -> List[EngineView]:
    system, machine = platform.system(), platform.machine()
    views = []
    for engine, available in zip(texts.ENGINES, engine_availability()):
        lead, rest = texts.platform_note(engine, system, machine)
        views.append(EngineView(
            engine=engine, label=texts.engine_label(engine, available),
            available=available, platform_lead=lead,
            platform_sentence=lead + rest,
            pre_warm_applies=engine == "conda",
            target_platform_applies=engine in texts.CONTAINER_ENGINES))
    return views


def _running(data_dir: Path) -> Optional[DeploymentRunningView]:
    held = preparation_state.current_holder(data_dir)
    if held is None:
        return None
    holder, what = held
    if what not in (marker.EXPORT_WHAT, marker.IMPORT_WHAT):
        return None
    return DeploymentRunningView(
        holder=holder, what=what,
        sentence=preparation_state.busy_sentence(holder, what))


def _interrupted(data_dir: Path) -> Optional[InterruptedImportView]:
    found = marker.interrupted_import(data_dir)
    if found is None:
        return None
    # The marker holds a file name; a path written by hand is cut to its
    # last part, so no path of this machine leaves it.
    bundle = os.path.basename(found.bundle.rstrip("/\\")) or marker.UNKNOWN
    named = marker.ImportMarker(bundle=bundle, started_at=found.started_at,
                                holder=found.holder)
    return InterruptedImportView(
        bundle=bundle, started_at=found.started_at, holder=found.holder,
        sentence=marker.interrupted_sentence(named))


# --------------------------------------------------------------------------- #
# The defaults
# --------------------------------------------------------------------------- #

def deployment_defaults(config: Mapping[str, Any]) -> DeploymentDefaults:
    """Folder ``~/Downloads`` when it exists, else the home folder; file
    name ``mobile_lab_bundle.tar.gz``; the configuration's ``kraken_db``."""
    home = os.path.expanduser("~")
    downloads = os.path.join(home, "Downloads")
    kraken_db = (config or {}).get("kraken_db")
    return DeploymentDefaults(
        folder=downloads if os.path.isdir(downloads) else home,
        filename=texts.DEFAULT_BUNDLE_NAME,
        kraken_db=kraken_db if isinstance(kraken_db, str) else "")


# --------------------------------------------------------------------------- #
# The estimate
# --------------------------------------------------------------------------- #

_estimate_memo: "OrderedDict[Tuple[Any, ...], EstimateView]" = OrderedDict()
_estimate_lock = threading.Lock()


def clear_estimate_memo() -> None:
    """Empty the estimate memo (both reset paths call this)."""
    with _estimate_lock:
        _estimate_memo.clear()


def _stamp(folder: Path) -> Tuple[str, Optional[int], Optional[int]]:
    try:
        st = os.stat(folder)
    except OSError:
        return str(folder), None, None
    return str(folder), st.st_mtime_ns, st.st_size


def _estimate_key(config: Mapping[str, Any], home: Path, engine: str,
                  pre_warm: bool) -> Tuple[Any, ...]:
    """Every input of ``estimate_bundle_size``: the options, the pipeline
    source named, and the (mtime_ns, size) stamp of each folder it sums
    (the five data folders, the mappings folder, the conda cache and the
    Nextflow plugin cache). A folder's stamp moves when an entry is added
    or removed directly in it, not when a file deeper down grows; a local
    pipeline checkout's contents are not stamped at all (only the source
    named), so a checkout that changes in place keeps its earlier size
    until another input moves."""
    from nanometa_live.core.workflow import bundle_manager as bm
    folders = tuple(home / d for d in bm._BUNDLE_SOURCE_DIRS) + (
        bm._mappings_dir_for(dict(config), home),
        home / bm._BUNDLED_CONDA_CACHE_DIRNAME,
        bm._nextflow_plugins_home())
    return (os.path.realpath(home), engine, pre_warm,
            str(config.get("pipeline_source") or ""),
            tuple(_stamp(f) for f in folders))


def normalise_estimate_query(engine: Any, pre_warm: Any) -> Tuple[str, bool]:
    """``(engine, pre_warm)`` as applied; nothing is refused. An engine
    other than the three is conda; ``pre_warm`` is true for the texts
    "true", "1", "yes" and "on" (case and surrounding whitespace ignored)
    and counts for conda only."""
    chosen = engine.strip().lower() if isinstance(engine, str) else ""
    if chosen not in texts.ENGINES:
        chosen = texts.ENGINES[0]
    if isinstance(pre_warm, str):
        warm = pre_warm.strip().lower() in ("true", "1", "yes", "on")
    else:
        warm = pre_warm is True
    return chosen, warm and chosen == "conda"


def estimate(config: Mapping[str, Any], engine: Any,
             pre_warm: Any) -> EstimateView:
    """The estimated size of a bundle of this installation for ``engine``
    and ``pre_warm`` (decision 11). Never raises."""
    from nanometa_live.core.workflow import bundle_manager as bm
    chosen, warm = normalise_estimate_query(engine, pre_warm)
    config = config or {}
    try:
        home = NanometaPaths.from_config(config).data_dir
        key = _estimate_key(config, home, chosen, warm)
        with _estimate_lock:
            held = _estimate_memo.get(key)
            if held is not None:
                _estimate_memo.move_to_end(key)
                return held
        size = bm.estimate_bundle_size(
            str(home), pre_warm=warm, config=dict(config),
            containerization=chosen)
    except Exception as exc:
        log_failure_once("The bundle size could not be estimated", exc,
                         logging.WARNING)
        return EstimateView(bytes=None, text=texts.ESTIMATE_FAILED.format(
            kind=type(exc).__name__))
    view = EstimateView(bytes=size, text=texts.ESTIMATE_TEXT.format(
        size=bm.human_size(size)))
    with _estimate_lock:
        _estimate_memo[key] = view
        _estimate_memo.move_to_end(key)
        while len(_estimate_memo) > ESTIMATE_MEMO_MAX:
            _estimate_memo.popitem(last=False)
    return view
