"""General alerts view model: one computation per results folder and epoch.

The Dashboard's general alerts (pathogen, quality and pipeline notices) come
from the alert engine (``core/utils/alert_engine.py``), one object per
process with a history. Computed once per reader, the history would advance
once per Dash tab, hub tick and API request, and two readers could hold
different lists. ``gather_notices`` therefore computes the list once per key
and hands every later reader with that key the same ``NoticeList``.

The key is the results folder (realpath), the loader's freshness epoch
(``check_data_freshness`` moves it when the results tree changes, settling
files included) and a signature of what changes the list without moving the
epoch: the run-state fields ``run_status_for_alerts`` reads, the active
watchlist entries (their thresholds and threat levels), the declared
negative controls and the available sample list. Epoch 0 means
``check_data_freshness`` never ran in this process (CLI, tests); those
callers bypass the memo, as the loaders' own epoch check does.

One lock serialises every computation: the engine's history is a plain list
and the hub thread, Dash's request threads and API request threads may all
ask at once. A failed computation is returned as one critical notice with
Dash's words and is not kept, so the next reader tries again.

The memo lives in the main process. Every reader today is synchronous
(``update_dashboard_alerts`` is not a background callback); a background
worker would start with an empty memo and an empty engine of its own.

The rules and words are those of ``_generate_alerts`` and the engine; the
icon of each level is the one ``create_alerts_list`` draws.
"""
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.alert_engine import TIMESTAMP_FORMAT

logger = logging.getLogger(__name__)

#: The levels, most severe first (the engine's ``AlertSeverity`` names).
LEVELS: Tuple[str, ...] = ("critical", "warning", "info", "success")

#: The Bootstrap icon of each level. dash: create_alerts_list severity_config
LEVEL_ICONS: Mapping[str, str] = {
    "critical": "bi-exclamation-octagon-fill",
    "warning": "bi-exclamation-circle-fill",
    "info": "bi-info-circle-fill",
    "success": "bi-check-circle-fill",
}

#: The kind of notice each engine category is listed under.
KIND_OF_CATEGORY: Mapping[str, str] = {
    "pathogen": "pathogen",
    "quality": "quality",
    "analysis": "quality",
    "system": "pipeline",
    "data": "pipeline",
    "completion": "pipeline",
}

#: The failed computation's words. dash: _get_error_alerts
ERROR_MESSAGE = "Error loading dashboard data: {error}"
ERROR_TIME_TEXT = "Just now"

_MEMO_MAX = 4

_notices_memo: "OrderedDict[tuple, NoticeList]" = OrderedDict()
_lock = threading.Lock()


@dataclass(frozen=True)
class Notice:
    kind: str  # pathogen | quality | pipeline
    level: str  # critical | warning | info | success
    icon: str
    message: str
    #: When the engine raised the alert (epoch seconds): the time of the
    #: computation for this key, the same for every reader.
    at: float
    at_text: str


@dataclass(frozen=True)
class NoticeList:
    notices: Tuple[Notice, ...]
    #: ``total`` and the number of notices at each of ``LEVELS``.
    counts: Mapping[str, int]


def _counts(notices: Sequence[Notice]) -> Dict[str, int]:
    counts = {"total": len(notices)}
    for level in LEVELS:
        counts[level] = sum(n.level == level for n in notices)
    return counts


EMPTY_NOTICES = NoticeList(notices=(), counts=_counts(()))


def _notice(alert: Mapping[str, Any]) -> Notice:
    level = alert.get("severity", "info")
    if level not in LEVEL_ICONS:
        level = "info"
    at_text = alert.get("timestamp", "")
    try:
        at = datetime.strptime(at_text, TIMESTAMP_FORMAT).timestamp()
    except (TypeError, ValueError):
        at = time.time()
    return Notice(
        kind=KIND_OF_CATEGORY.get(alert.get("category", ""), "pipeline"),
        level=level, icon=LEVEL_ICONS[level],
        message=alert.get("message", ""), at=at, at_text=at_text)


def _error_notices(exc: BaseException) -> NoticeList:
    notice = Notice(
        kind="pipeline", level="critical", icon=LEVEL_ICONS["critical"],
        message=ERROR_MESSAGE.format(error=str(exc) or type(exc).__name__),
        at=time.time(), at_text=ERROR_TIME_TEXT)
    return NoticeList(notices=(notice,), counts=_counts((notice,)))


def _has_list(config: Optional[Mapping[str, Any]], main_dir: Optional[str],
              status: Optional[Mapping[str, Any]],
              available_samples: Optional[Sequence[str]]) -> bool:
    """Whether Dash would compute the list: dash: _should_load_data."""
    if not config or not status or not main_dir:
        return False
    return bool(
        config.get("visualization_only", False)
        or status.get("running", False)
        or status.get("completed", False)
        or (available_samples and len(available_samples) > 1)
        or os.path.isdir(os.path.join(main_dir, "kraken2")))


def _signature(config: Mapping[str, Any], status: Mapping[str, Any],
               available_samples: Sequence[str]) -> tuple:
    from nanometa_live.app.tabs.dashboard_helpers import (
        _get_active_watchlist_entries, run_status_for_alerts,
    )
    watched = _get_active_watchlist_entries(dict(config))
    return (
        tuple(sorted(run_status_for_alerts(dict(status)).items())),
        repr(watched),
        tuple(sorted(config.get("negative_control_samples") or ())),
        tuple(available_samples or ()),
    )


def _compute(config: Mapping[str, Any], main_dir: str,
             status: Mapping[str, Any],
             available_samples: Sequence[str]) -> NoticeList:
    """The list Dash's two callbacks build: the overall status of
    ``compute_overall_status_cache``, then ``_generate_alerts``."""
    from nanometa_live.app.tabs.dashboard_helpers import (
        _calculate_overall_status, _collect_samples_data, _generate_alerts,
        run_status_for_alerts,
    )
    from nanometa_live.viewmodels.verdict import resolve_samples

    config = dict(config)
    samples = resolve_samples(main_dir, list(available_samples or ()))
    overall = _calculate_overall_status(
        main_dir, config, samples, bool(status.get("running", False)))
    overall.update(run_status_for_alerts(dict(status)))
    alerts = _generate_alerts(overall, main_dir, config,
                              _collect_samples_data(main_dir, samples))
    notices = tuple(_notice(a) for a in alerts)
    return NoticeList(notices=notices, counts=_counts(notices))


def gather_notices(*, config: Optional[Mapping[str, Any]],
                   main_dir: Optional[str],
                   status: Optional[Mapping[str, Any]],
                   available_samples: Optional[Sequence[str]]) -> NoticeList:
    """The general alerts for ``main_dir``, computed once per key.

    ``status`` is the backend status, ``available_samples`` the sample list
    with "All Samples", as Dash's stores hold them. Never raises: a failed
    computation is one critical notice (not kept). Readers with the same key
    receive the same object; treat it as read-only.
    """
    if not _has_list(config, main_dir, status, available_samples):
        return EMPTY_NOTICES
    with _lock:
        try:
            epoch = loader_utils._freshness_epoch
            key = None
            if epoch != 0:
                key = (os.path.realpath(main_dir), epoch,
                       _signature(config, status, available_samples))
                cached = _notices_memo.get(key)
                if cached is not None:
                    _notices_memo.move_to_end(key)
                    return cached
            result = _compute(config, main_dir, status, available_samples)
        except Exception as exc:
            logger.error("General alerts for %s could not be computed: %s",
                         main_dir, exc, exc_info=True)
            return _error_notices(exc)
        if key is not None:
            _notices_memo[key] = result
            while len(_notices_memo) > _MEMO_MAX:
                _notices_memo.popitem(last=False)
        return result


def clear_notices_memo() -> None:
    """Forget every computed list (run boundaries, perf cold cells)."""
    with _lock:
        _notices_memo.clear()
