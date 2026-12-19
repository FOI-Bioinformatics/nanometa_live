"""General alerts view model: one computation per results folder and epoch.

The Dashboard's general alerts (pathogen, quality, system, data, analysis
and completion notices) come from the alert engine
(``core/utils/alert_engine.py``), one object per process with a history.
Computed once per reader, the history would advance once per Dash tab, hub
tick and API request, and two readers could hold different lists.
``gather_notices`` therefore computes the list once per key and hands every
later reader with that key the same ``NoticeList``.

The key is the results folder (realpath), the loader's freshness epoch
(``check_data_freshness`` moves it when the results tree changes, settling
files included) and a signature of what changes a notice without moving the
epoch: of the backend status, exactly what the engine's rules put in a
message (whether the run has completed and is not running, the error count,
and the backlog only while it is above the engine's threshold; the processed
count reaches only technical details, which a ``Notice`` does not carry), the
active watchlist entries (their thresholds and threat levels), the declared
negative controls and the available sample list. Epoch 0 means
``check_data_freshness`` never ran in this process (CLI, tests); those
callers bypass the memo, as the loaders' own epoch check does.

Two inputs are in neither the epoch nor the key: the database profile
(whether GTDB name variants are generated, read by the pathogen check) and
the ``nanoplot/`` folder, which is not among the folders the freshness
epoch watches. A change of either alone waits for the next epoch; Dash's own
memos (``_dangerous_check_memo``, the fingerprint gate, the NanoPlot epoch
shortcut) share this limit.

A short lock guards the memo; each key has its own lock for its computation,
so a memo hit never waits behind another key and two first readers of one
key compute once. Computations of different keys run side by side; the
engine guards its history itself. A failed computation is returned as one
critical notice that says the alerts could not be computed and why, and is
not kept, so the next reader tries again; it is logged at WARNING once per
folder and message (the traceback at DEBUG on every attempt), and the
recovery once at INFO. (Dash shows "No Active Alerts / System is operating
normally" when its status computation fails; that claims a state nobody
checked, and is corrected here.)

The groups are Dash's (those of its former list builder
``create_alerts_list``; Dash now renders these groups): the alerts in Dash's
severity order, grouped by the engine's category; "Pathogen Alerts",
"Quality Alerts" and "Pipeline Alerts" first, in that order, then every
other category in its order of appearance under "<Category> Alerts". The
engine has no "pipeline" category; only the failed computation's notice
carries it, as Dash's error alert (which has no category) does. One
correction: the pathogen group lists at most the alert panel's
``ALERT_PANEL_CARD_CAP`` notices, in threat order, and states the rest in the
panel's overflow sentence (``hidden_count``, ``hidden_text``); ``notices`` and
``counts`` keep every notice. Dash's list renders these groups
(``dashboard_render.notice_list_component``).

The memo lives in the main process. Every reader today is synchronous
(``update_dashboard_alerts`` is not a background callback); a background
worker would start with an empty memo and an empty engine of its own.

The rules and words are those of ``_generate_alerts`` and the engine; the
icon of each level is the one Dash's list drew.
"""
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.alert_engine import TIMESTAMP_FORMAT

logger = logging.getLogger(__name__)

#: The levels, most severe first (the engine's ``AlertSeverity`` names).
LEVELS: Tuple[str, ...] = ("critical", "warning", "info", "success")

#: The Bootstrap icon of each level, as Dash's former create_alerts_list:
#: severity_config
LEVEL_ICONS: Mapping[str, str] = {
    "critical": "bi-exclamation-octagon-fill",
    "warning": "bi-exclamation-circle-fill",
    "info": "bi-info-circle-fill",
    "success": "bi-check-circle-fill",
}

#: The order the list sorts levels in (unknown levels sort as info).
#: as Dash's former create_alerts_list: severity_order
LEVEL_ORDER: Mapping[str, int] = {
    "critical": 0, "warning": 1, "info": 2, "success": 3}

#: The groups listed first, in this order, and their headings.
#: as Dash's former create_alerts_list: category_map
FIRST_GROUPS: Tuple[Tuple[str, str], ...] = (
    ("pathogen", "Pathogen Alerts"),
    ("quality", "Quality Alerts"),
    ("pipeline", "Pipeline Alerts"),
)

#: The group that is capped as the alert panel is.
PATHOGEN_KIND = "pathogen"

#: The heading of any other group, as Dash's former create_alerts_list:
#: cat_key.title() + " Alerts"
OTHER_GROUP_HEADING = "{title} Alerts"

#: The kind of a notice whose alert names no category, as Dash's former
#: create_alerts_list: alert.get("category", "pipeline")
DEFAULT_KIND = "pipeline"

#: The failed computation's words (a correction of Dash's idle words).
ERROR_MESSAGE = "The alerts could not be computed: {error}"

_MEMO_MAX = 4
_LOGGED_FAILURES_MAX = 8

_notices_memo: "OrderedDict[tuple, NoticeList]" = OrderedDict()
#: Locks of the computations in flight, by key; an entry lives as long as
#: its computation.
_computing: Dict[tuple, threading.Lock] = {}
#: The failure message last logged per results folder (log dedup, bounded).
_logged_failures: "OrderedDict[str, str]" = OrderedDict()
_lock = threading.Lock()


@dataclass(frozen=True)
class Notice:
    #: The engine's category verbatim: pathogen, quality, system, data,
    #: analysis, completion; pipeline only for the failed computation.
    kind: str
    level: str  # critical | warning | info | success
    icon: str
    message: str
    #: When this list was computed (epoch seconds), the same for every
    #: reader of it. The engine stamps each alert when it builds it and
    #: keeps no record of when an alert was first raised.
    at: float
    #: ``at`` as Dash writes an alert's time (``TIMESTAMP_FORMAT``).
    at_text: str
    #: Dash's list draws a resolved alert differently; the engine never
    #: marks one resolved, so this is always False.
    resolved: bool = False
    #: The organism a pathogen notice names; None for the other kinds.
    subject: Optional[str] = None


@dataclass(frozen=True)
class NoticeGroup:
    kind: str
    heading: str
    #: In Dash's order within the group (most severe first). The pathogen
    #: group holds at most ``ALERT_PANEL_CARD_CAP`` notices, as the alert
    #: panel holds at most that many cards.
    notices: Tuple[Notice, ...]
    #: Notices of this group the cap hides (only the pathogen group is
    #: capped), and the sentence that states them (the alert panel's
    #: ``overflow_sentence``); 0 and None when nothing is hidden.
    hidden_count: int = 0
    hidden_text: Optional[str] = None


@dataclass(frozen=True)
class NoticeList:
    #: Every notice, in the engine's order (most severe first): the cap
    #: hides notices from ``groups`` only, never from here or ``counts``.
    notices: Tuple[Notice, ...]
    #: ``total`` and the number of notices at each of ``LEVELS`` (read-only).
    counts: Mapping[str, int]
    #: The same notices as Dash's list groups them, in Dash's order.
    groups: Tuple[NoticeGroup, ...] = ()
    #: When this list was computed (epoch seconds); None for the list that
    #: is not computed (``EMPTY_NOTICES``: Dash would not compute one). A
    #: memo hit returns the list with the time of its computation.
    computed_at: Optional[float] = None


def _counts(notices: Sequence[Notice]) -> Mapping[str, int]:
    counts = {"total": len(notices)}
    for level in LEVELS:
        counts[level] = sum(n.level == level for n in notices)
    return MappingProxyType(counts)


def _capped_group(kind: str, heading: str,
                  members: Sequence[Notice]) -> NoticeGroup:
    """The pathogen group: the first ``ALERT_PANEL_CARD_CAP`` notices in
    threat order (the engine's detections arrive threat-sorted and the
    level sort keeps their order), and the count and names of the rest in
    the alert panel's words. Caps hide notices, never state."""
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    shown = tuple(members[:ALERT_PANEL_CARD_CAP])
    hidden = members[ALERT_PANEL_CARD_CAP:]
    if not hidden:
        return NoticeGroup(kind, heading, shown)
    from nanometa_live.viewmodels.alerts import (
        OVERFLOW_NAMES_SHOWN, overflow_sentence)
    names = [n.subject or "?" for n in hidden[:OVERFLOW_NAMES_SHOWN]]
    return NoticeGroup(kind, heading, shown, hidden_count=len(hidden),
                       hidden_text=overflow_sentence(len(hidden), names))


def _groups(notices: Sequence[Notice]) -> Tuple[NoticeGroup, ...]:
    ordered = sorted(notices, key=lambda n: LEVEL_ORDER.get(n.level, 2))
    by_kind: Dict[str, list] = {}
    for notice in ordered:
        by_kind.setdefault(notice.kind, []).append(notice)
    groups = []
    for kind, heading in FIRST_GROUPS:
        if kind == PATHOGEN_KIND and kind in by_kind:
            groups.append(_capped_group(kind, heading, by_kind.pop(kind)))
        elif kind in by_kind:
            groups.append(NoticeGroup(kind, heading, tuple(by_kind.pop(kind))))
    for kind, members in by_kind.items():
        groups.append(NoticeGroup(
            kind, OTHER_GROUP_HEADING.format(title=kind.title()),
            tuple(members)))
    return tuple(groups)


def _notice_list(notices: Tuple[Notice, ...],
                 computed_at: Optional[float] = None) -> NoticeList:
    return NoticeList(notices=notices, counts=_counts(notices),
                      groups=_groups(notices), computed_at=computed_at)


EMPTY_NOTICES = _notice_list(())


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
        kind=alert.get("category") or DEFAULT_KIND,
        level=level, icon=LEVEL_ICONS[level],
        message=alert.get("message", ""), at=at, at_text=at_text,
        resolved=bool(alert.get("resolved", False)),
        subject=alert.get("subject"))


def error_notices(exc: BaseException) -> NoticeList:
    """The list of a computation that failed: one critical notice that says
    the alerts could not be computed and why (also a caller's guard)."""
    at = time.time()
    notice = Notice(
        kind=DEFAULT_KIND, level="critical", icon=LEVEL_ICONS["critical"],
        message=ERROR_MESSAGE.format(error=str(exc) or type(exc).__name__),
        at=at, at_text=datetime.fromtimestamp(at).strftime(TIMESTAMP_FORMAT))
    return _notice_list((notice,), computed_at=at)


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


def _status_signature(status: Mapping[str, Any]) -> tuple:
    """What of the backend status reaches a notice's words.

    ``_check_data_processing`` states the completion when the run completed
    and is not running, and the backlog (with its count) only above
    ``max_pending_files``; ``_check_system_status`` states the error count.
    ``processed_files`` reaches only ``technical_details``.
    """
    from nanometa_live.app.tabs.dashboard_helpers import run_status_for_alerts
    from nanometa_live.core.utils.alert_engine import get_alert_engine

    run = run_status_for_alerts(dict(status))
    threshold = get_alert_engine().alert_rules["system"]["max_pending_files"]
    pending = run["pending_files"]
    return (run["completed"] and not run["running"], run["error_count"],
            pending if pending > threshold else None)


def _signature(config: Mapping[str, Any], status: Mapping[str, Any],
               available_samples: Sequence[str]) -> tuple:
    from nanometa_live.app.tabs.dashboard_helpers import (
        _get_active_watchlist_entries,
    )
    watched = _get_active_watchlist_entries(dict(config))
    return (
        _status_signature(status),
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
    return _notice_list(tuple(_notice(a) for a in alerts),
                        computed_at=time.time())


def _log_failure(folder: str, exc: BaseException) -> None:
    """WARNING once per folder and message, the traceback at DEBUG."""
    message = str(exc) or type(exc).__name__
    logger.debug("General alerts for %s could not be computed: %s",
                 folder, message, exc_info=exc)
    with _lock:
        if _logged_failures.get(folder) == message:
            return
        _logged_failures[folder] = message
        _logged_failures.move_to_end(folder)
        while len(_logged_failures) > _LOGGED_FAILURES_MAX:
            _logged_failures.popitem(last=False)
    logger.warning("General alerts for %s could not be computed: %s",
                   folder, message)


def _log_recovery(folder: str) -> None:
    with _lock:
        if _logged_failures.pop(folder, None) is None:
            return
    logger.info("General alerts for %s are computed again", folder)


def _computed(config, main_dir, status, available_samples
              ) -> Tuple[NoticeList, bool]:
    """The list, and whether it may be kept (a failure is not)."""
    folder = os.path.realpath(main_dir)
    try:
        result = _compute(config, main_dir, status, available_samples)
    except Exception as exc:
        _log_failure(folder, exc)
        return error_notices(exc), False
    _log_recovery(folder)
    return result, True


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
    epoch = loader_utils._freshness_epoch
    if epoch == 0:
        return _computed(config, main_dir, status, available_samples)[0]
    try:
        key = (os.path.realpath(main_dir), epoch,
               _signature(config, status, available_samples))
    except Exception as exc:
        _log_failure(os.path.realpath(main_dir), exc)
        return error_notices(exc)
    with _lock:
        cached = _notices_memo.get(key)
        if cached is not None:
            _notices_memo.move_to_end(key)
            return cached
        key_lock = _computing.setdefault(key, threading.Lock())
    with key_lock:
        with _lock:
            cached = _notices_memo.get(key)
            if cached is not None:
                return cached
        result, keep = _computed(config, main_dir, status, available_samples)
        with _lock:
            if keep:
                _notices_memo[key] = result
                while len(_notices_memo) > _MEMO_MAX:
                    _notices_memo.popitem(last=False)
            if _computing.get(key) is key_lock:
                del _computing[key]
        return result


def clear_notices_memo() -> None:
    """Forget every computed list (run boundaries, perf cold cells)."""
    with _lock:
        _notices_memo.clear()
        _logged_failures.clear()
