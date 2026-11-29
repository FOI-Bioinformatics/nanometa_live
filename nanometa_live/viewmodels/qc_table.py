"""The Quality Control tab's Sample Breakdown table as a view.

One row per sample of ``get_available_samples`` (in its order, "All
Samples" skipped), whatever sample is selected: the filtered reads and the
classification rate since the run started and in the latest batch, the
mean read quality and a status. The measures come from
``core/utils/qc_loaders.sample_statistics_records``; every band, word and
text is decided here, for the Dash table and ``GET /qc/samples`` alike.

The rules are those of today's table (``update_per_sample_table`` in
``app/tabs/qc_tab.py``, the column definitions of ``_qc_per_sample_table``
in ``app/layouts/qc_layout.py``):

- the rate cells are good from 80% and fair from 50% (``CELL_RATE_BANDS``);
- the status follows the cumulative rate, Complete from 70% and Review
  from 50% (``STATUS_BANDS``), No Data for a sample without reads. The two
  thresholds differ, so a rate of 75% is a Complete status beside a fair
  cell; both are kept as Dash has them, an open question for the project
  owner, as is the word "Complete" for a classification rate;
- the mean read quality is good from Q15 and fair from Q10
  (``MEAN_Q_BANDS``); fastp reports none, so a fastp run's cell is not
  measured and reads "--", the text Dash's cell shows for a null value.

One correction applies (C3): a count or rate that was not measured is None
with ``NO_VALUE_TEXT``, where Dash shows 0, "0%" and the Issue status of a
0% rate. A rate needs Kraken2 reads: without them it is not measured, and
the status is No Data. A latest batch measured at 0% classified is poor;
Dash left 0 uncoloured, as 0 stood for "not measured" there.

A second correction (C15): the latest-batch horizon is the cumulative one
only for a sample without per-batch reports (``has_batch_report``, a glob
in the memoised build). When the newest batch report is present but cannot
be read, or counts no reads, the latest cells are not measured; Dash showed
the cumulative figures there as the latest batch's.

Dash shows the status as a symbol and a word in one string
(``STATUS_GLYPHS``); the view sends the code, its word and ``status_rank``,
by which a browser sorts the column with Issue first (Dash sorts the
symbol-prefixed strings by code point).

``gather_qc_table`` holds the one cache of this module: the table built
once per (results folder realpath, loader freshness epoch), cleared by both
reset paths (``clear_qc_table_memo``). Negative controls are applied per
request from the caller's configuration, so Dash and the API share one
build.
"""
import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.attribution import is_negative_control
from nanometa_live.core.utils.classification_loaders import has_batch_report
from nanometa_live.core.utils.qc_loaders import sample_statistics_records
from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
    Banded,
)

logger = logging.getLogger(__name__)

STATUS_COMPLETE, STATUS_REVIEW, STATUS_ISSUE, STATUS_NO_DATA = (
    "complete", "review", "issue", "no_data")
STATUS_LABELS = {STATUS_COMPLETE: "Complete", STATUS_REVIEW: "Review",
                 STATUS_ISSUE: "Issue", STATUS_NO_DATA: "No Data"}
#: The symbol Dash's status cell puts before the word.
STATUS_GLYPHS = {STATUS_COMPLETE: "✓", STATUS_REVIEW: "⚠",
                 STATUS_ISSUE: "✗", STATUS_NO_DATA: "○"}
#: The order of a sort by status: Issue first. No Data has no rank (None):
#: without reads there is no classification rate to rank, and a sort places
#: it last in either direction, as any value not measured.
STATUS_RANKS = {STATUS_ISSUE: 0, STATUS_REVIEW: 1, STATUS_COMPLETE: 2}

#: (poor below, fair below) of each band; a value at or above "fair
#: below" is good. The status reads Complete where the rate cells read good.
CELL_RATE_BANDS: Tuple[float, float] = (50.0, 80.0)
STATUS_BANDS: Tuple[float, float] = (50.0, 70.0)
MEAN_Q_BANDS: Tuple[float, float] = (10.0, 15.0)
LEVEL_LABELS = {LEVEL_GOOD: "Good", LEVEL_FAIR: "Fair", LEVEL_POOR: "Poor",
                LEVEL_NOT_MEASURED: "Not measured"}

STATE_OK, STATE_NO_RESULTS, STATE_EMPTY, STATE_ERROR = (
    "ok", "no_results", "empty", "error")
NO_RESULTS_MESSAGE = "Start an analysis to view per-sample quality."
EMPTY_MESSAGE = "No samples have been found in the results folder yet."
ERROR_PREFIX = "The sample table could not be read: "


@dataclass(frozen=True)
class QcTableRow:
    """One sample's row. ``position`` is its place in Dash's order (the
    sample list's). A count that was not measured is None."""
    sample: str
    display_name: str
    position: int
    reads_cumul: Optional[int]
    rate_cumul: Banded
    reads_latest: Optional[int]
    rate_latest: Banded
    mean_q: Banded
    status: str
    status_label: str
    status_rank: Optional[int]
    negative_control: bool


@dataclass(frozen=True)
class QcTable:
    """The table: ``state`` is ``ok``, ``no_results`` (no results folder),
    ``empty`` (no sample found) or ``error``; ``message`` says why there
    are no rows."""
    state: str
    message: str
    rows: Tuple[QcTableRow, ...]


def _level(value: Optional[float], bands: Tuple[float, float]) -> str:
    if value is None:
        return LEVEL_NOT_MEASURED
    poor_below, fair_below = bands
    if value < poor_below:
        return LEVEL_POOR
    return LEVEL_FAIR if value < fair_below else LEVEL_GOOD


def table_status(rate: Optional[float], reads: Optional[int]) -> str:
    """The status of a row from its cumulative rate and filtered reads.

    No Data without reads or without a rate; Complete from 70%, Review
    from 50%, Issue below. Dash's present table passes its 0 for a rate it
    did not measure, which gives Issue there (C3).
    """
    if not reads or rate is None:
        return STATUS_NO_DATA
    level = _level(rate, STATUS_BANDS)
    return {LEVEL_GOOD: STATUS_COMPLETE, LEVEL_FAIR: STATUS_REVIEW}.get(
        level, STATUS_ISSUE)


def _rate_cell(rate: Optional[float]) -> Banded:
    level = _level(rate, CELL_RATE_BANDS)
    text = NO_VALUE_TEXT if rate is None else f"{rate}%"
    return Banded(value=rate, text=text, level=level,
                  label=LEVEL_LABELS[level])


def _mean_q_cell(quality: Optional[float]) -> Banded:
    """The mean read quality, printed as Dash's grid prints a number
    (``12`` for 12.0); "--" when not measured, as Dash's cell shows it."""
    if quality is None:
        return Banded(value=None, text="--", level=LEVEL_NOT_MEASURED,
                      label=LEVEL_LABELS[LEVEL_NOT_MEASURED])
    quality = float(quality)
    level = _level(quality, MEAN_Q_BANDS)
    return Banded(value=quality, text=f"{quality:g}", level=level,
                  label=LEVEL_LABELS[level])


def _latest_reads(rec: Mapping[str, Any], has_batch: bool) -> Optional[int]:
    """The latest batch's reads (C15). With a per-batch report on disk they
    are the newest report's own, None when it cannot be read or counts no
    reads; without one the latest horizon is the cumulative, as in Dash."""
    own, k_cumul = rec["kraken_reads_latest"], rec["kraken_reads_cumul"]
    if has_batch:
        return own or None
    if own or not k_cumul:
        return own
    return k_cumul


def _row(rec: Mapping[str, Any], position: int,
         has_batch: bool) -> QcTableRow:
    """One row from a sample's measures (``sample_statistics_records``);
    ``has_batch`` is whether the sample has a per-batch report."""
    k_cumul = rec["kraken_reads_cumul"]
    k_latest = _latest_reads(rec, has_batch)
    measured = rec["qc_reads"] is not None or k_cumul is not None
    reads_cumul = int(rec["reads_cumul"]) if measured else None
    rate_cumul = (float(rec["classified_rate_cumul_num"]) if k_cumul
                  else None)
    rate_latest = (float(rec["classified_rate_latest_num"]) if k_latest
                   else None)
    status = table_status(rate_cumul, reads_cumul)
    sample = rec["sample"]
    return QcTableRow(
        sample=sample, display_name=display_sample_name(sample),
        position=position, reads_cumul=reads_cumul,
        rate_cumul=_rate_cell(rate_cumul),
        reads_latest=int(k_latest) if k_latest is not None else None,
        rate_latest=_rate_cell(rate_latest),
        mean_q=_mean_q_cell(rec["mean_quality"]),
        status=status, status_label=STATUS_LABELS[status],
        status_rank=STATUS_RANKS.get(status),
        negative_control=is_negative_control(sample, {}))


def build_qc_table(main_dir: Optional[str]) -> QcTable:
    """The table of the results folder ``main_dir``, uncached. Negative
    controls are those the sample names identify; ``gather_qc_table``
    applies the configuration's."""
    if not main_dir or not os.path.isdir(main_dir):
        return QcTable(state=STATE_NO_RESULTS, message=NO_RESULTS_MESSAGE,
                       rows=())
    try:
        rows = tuple(
            _row(rec, i, has_batch_report(main_dir, rec["sample"]))
            for i, rec in enumerate(sample_statistics_records(main_dir)))
    except Exception as exc:
        # The routes log once per message (plan 3b rule).
        logger.debug("QC table: reading %s failed", main_dir, exc_info=True)
        return QcTable(state=STATE_ERROR,
                       message=ERROR_PREFIX + (str(exc) or type(exc).__name__),
                       rows=())
    if not rows:
        return QcTable(state=STATE_EMPTY, message=EMPTY_MESSAGE, rows=())
    return QcTable(state=STATE_OK, message="", rows=rows)


def _with_controls(table: QcTable,
                   config: Optional[Mapping[str, Any]]) -> QcTable:
    """``table`` with the configuration's negative controls; the table
    itself when they change no row."""
    cfg = dict(config or {})
    rows, changed = [], False
    for row in table.rows:
        flag = is_negative_control(row.sample, cfg)
        if flag != row.negative_control:
            row, changed = replace(row, negative_control=flag), True
        rows.append(row)
    return replace(table, rows=tuple(rows)) if changed else table


# --------------------------------------------------------------------------- #
# The table, once per results folder and epoch
# --------------------------------------------------------------------------- #

#: Tables kept; a few results folders at most are read at once.
_TABLE_MEMO_MAX = 4
_table_memo: "OrderedDict[tuple, QcTable]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its
#: build, so concurrent readers of one key build once.
_table_computing: Dict[tuple, threading.Lock] = {}
_table_lock = threading.Lock()


def _memoised(key: tuple, main_dir: str) -> QcTable:
    with _table_lock:
        cached = _table_memo.get(key)
        if cached is not None:
            _table_memo.move_to_end(key)
            return cached
        key_lock = _table_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _table_lock:
                cached = _table_memo.get(key)
            if cached is not None:
                return cached
            table = build_qc_table(main_dir)
            if table.state != STATE_ERROR:
                with _table_lock:
                    _table_memo[key] = table
                    while len(_table_memo) > _TABLE_MEMO_MAX:
                        _table_memo.popitem(last=False)
            return table
        finally:
            with _table_lock:
                if _table_computing.get(key) is key_lock:
                    del _table_computing[key]


def gather_qc_table(*, config: Optional[Mapping[str, Any]],
                    main_dir: Optional[str]) -> QcTable:
    """``build_qc_table`` once per (results folder realpath, loader
    freshness epoch), with the configuration's negative controls.

    ``main_dir`` None resolves the folder from ``config`` as the Dash tab
    does. The table loads every sample's reports and QC figures, and every
    open tab asks for it after each change; the epoch
    (``check_data_freshness``) moves when a watched results folder changes.
    Epoch 0 (the freshness check never ran in this process) bypasses the
    memo, as the loaders' own epoch check does. A table in the error state
    is not kept. A short lock guards the memo and each key has its own lock
    for its build (as ``gather_sample_table``): readers of one key that
    arrive together build once, and a hit never waits behind another key's
    build. Not in the key: the ``nanoplot/`` folders, which the epoch does
    not watch. Treat the table as read-only.
    """
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config or {})
    epoch = loader_utils._freshness_epoch
    if not main_dir or not os.path.isdir(main_dir) or epoch == 0:
        table = build_qc_table(main_dir)
    else:
        table = _memoised((os.path.realpath(main_dir), epoch), main_dir)
    return _with_controls(table, config)


def clear_qc_table_memo() -> None:
    """Forget every built table (run boundaries, perf cold cells)."""
    with _table_lock:
        _table_memo.clear()
