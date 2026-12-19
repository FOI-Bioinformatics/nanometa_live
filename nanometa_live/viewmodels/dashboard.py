"""Dashboard view model.

What the Dashboard states beside the verdict banner and the alert panel:
the Sequences Analyzed and Organisms Found tiles of one sample or of all
samples together, the Sample Quality card, the waiting-for-first-batch
banner, when the results last changed, and the sample table. The HTTP API
serialises these objects and the Dash tab is to render from them, so the
two cannot state different things. Every count, level and word is decided
here or in the helpers named below.

The rules are those of today's callbacks in ``app/tabs/dashboard_tab.py``:
sequences analysed are root plus unclassified (``get_classification_stats``);
organisms found is ``count_organisms_found``; the Sample Quality card is the
mean read quality of the whole results folder (NanoPlot, else the QC
statistics), whatever sample is selected; the table rows are
``dashboard_helpers.sample_measures`` with Dash's own formatting functions.
Three quality notions are carried over unchanged (the card's mean Q level,
the table's grade from the unclassified share, the alerts' estimate); which
of them should remain is an open question for the project owner.

One difference from Dash is deliberate: a number that was not measured is
None, where Dash shows "0" (a sample whose report has not been read, a
load that failed). The state or the row's status says why.

``gather_sample_table`` holds the one cache of this module: the table built
once per (results folder, loader freshness epoch, sample list), cleared by
both reset paths (``clear_sample_table_memo``). The tiles are not cached:
their load is the loader caches' own.
"""
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.app.tabs.dashboard_helpers import (
    SAMPLE_GRADE_LABELS,
    SAMPLE_STATUS_LABELS,
    SampleMeasures,
    format_match_rate,
    format_sample_bases,
    format_sample_n50,
    sample_measures,
)
from nanometa_live.app.utils.callback_helpers import get_classification_stats
from nanometa_live.app.utils.first_batch import first_batch_seen
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.taxonomy.ranks import count_organisms_found
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.classification_loaders import (
    load_kraken_data, sample_has_report_file,
)
from nanometa_live.core.utils.qc_loaders import get_qc_stats, load_nanoplot_stats
from nanometa_live.viewmodels.organisms import (
    ALL_SAMPLES, NO_OUTPUT_MESSAGE, NOT_MEASURED_MESSAGE,
)
from nanometa_live.viewmodels.run import status_time_seconds
from nanometa_live.viewmodels.samples import SampleInfo

logger = logging.getLogger(__name__)

#: The Sample Quality levels: the lowest mean read quality (Q) of each
#: level, highest first. A lower value is ``MEAN_Q_BELOW``. The Dash card
#: and ``QualityScoreBadge`` read these; they are the one definition.
MEAN_Q_LEVELS: Tuple[Tuple[float, str], ...] = (
    (20.0, "excellent"), (15.0, "good"), (10.0, "fair"))
MEAN_Q_BELOW = "poor"
#: The word of each level. A card without a measured level shows "--".
QUALITY_LEVEL_LABELS = {"excellent": "Excellent", "good": "Good",
                        "fair": "Fair", "poor": "Poor"}
NO_VALUE_TEXT = "--"

#: The waiting banner. It is shown while a run is active and no tracked
#: output folder holds a non-empty file, for at most ``WAITING_MAX_S``;
#: longer than that the verdict banner states the failure.
WAITING_SENTENCE = "Pipeline running. Waiting for first batch."
WAITING_DETAIL = ("Typically 30 to 90 seconds; depends on input throughput "
                  "and Kraken2 database load.")
WAITING_MAX_S = 600

NO_DATA_TITLE = "No Data"
NO_RESULTS_MESSAGE = "Select a sample or start an analysis to view results"
NOT_MEASURED_ANY_MESSAGE = "No report could be read for any sample yet."
ERROR_TITLE = "Dashboard data could not be read"


@dataclass(frozen=True)
class QualityCard:
    """The Sample Quality card: the results folder's mean read quality.

    ``level`` is ``excellent``, ``good``, ``fair`` or ``poor`` when a mean Q
    was measured (``mean_q`` None means not measured); ``pending`` when none
    was found, ``no_reads`` when the QC
    statistics count no reads, ``error`` when the load raised. ``label`` is
    the word Dash shows ("--" without a level); ``mean_q_text`` is "Q17.3",
    or "" without a value.
    """
    level: str
    label: str
    mean_q: Optional[float]
    mean_q_text: str


@dataclass(frozen=True)
class DashboardView:
    """The Dashboard's tiles of one sample, or of all samples together.

    ``state`` is ``ok``, ``no_results`` (no results folder), ``no_output``
    (the sample produced nothing), ``not_measured`` (no report could be read
    yet) or ``error`` (the load raised), as in ``OrganismsView``. The two
    counts are None in every state but ``ok``: None means not measured,
    never zero. ``quality``, ``waiting`` and ``data_changed_at`` describe the
    results folder and do not depend on the sample. ``data_changed_at`` is
    the caller's time (epoch seconds) at which it last saw the results
    change (the hub's ``HubSnapshot.data_changed_at``; Dash's fingerprint
    Store), None when the caller has none or there is no results folder.
    The first value is the moment the results were first observed by this
    server, not the age of the data: a text built on it states when the
    data was last seen to change, never how old the data is.
    """
    sample: str
    state: str
    title: str
    message: str
    sequences_analysed: Optional[int]
    organisms_found: Optional[int]
    quality: QualityCard
    waiting: Optional[str]
    data_changed_at: Optional[float]
    #: When ``waiting`` stops applying (epoch seconds, the server's clock):
    #: the run's start plus ``WAITING_MAX_S``, so a client drops the
    #: sentence at the cut-off without a new response. None without a
    #: sentence or without a known start (no cut-off then).
    waiting_until: Optional[float] = None


@dataclass(frozen=True)
class SampleTableRow:
    """One row of the sample table: each number and the text Dash shows.

    ``status`` is ``processing``, ``no_reads``, ``complete``,
    ``needs_review``, ``issue`` or ``error``; ``grade`` (the "Sample Quality"
    column, from the unclassified share) ``pending``, ``no_reads``, ``good``,
    ``fair``, ``poor`` or ``error``. None means not measured, never zero:
    ``reads`` and ``species`` are None when the sample was not measured
    (status ``processing`` or ``error``); ``bases``, ``n50`` and
    ``match_rate`` are None where the text is "--" (no QC figure, or no
    classified share).
    """
    sample: str
    display_name: str
    status: str
    status_label: str
    grade: str
    grade_label: str
    reads: Optional[int]
    bases: Optional[int]
    bases_text: str
    n50: Optional[int]
    n50_text: str
    species: Optional[int]
    match_rate: Optional[float]
    match_rate_text: str
    negative_control: bool
    has_output: bool


def mean_q_level(mean_q: float) -> str:
    """The Sample Quality level of a mean read quality."""
    for floor, level in MEAN_Q_LEVELS:
        if mean_q >= floor:
            return level
    return MEAN_Q_BELOW


def _no_level(level: str) -> QualityCard:
    return QualityCard(level=level, label=NO_VALUE_TEXT, mean_q=None,
                       mean_q_text="")


def gather_quality(main_dir: Optional[str]) -> QualityCard:
    """The card ``update_quality_card`` shows: NanoPlot's mean read quality
    of the folder (which falls back to seqkit), else the QC statistics'."""
    if not main_dir or not os.path.isdir(main_dir):
        return _no_level("pending")
    try:
        nanoplot = load_nanoplot_stats(main_dir)
        mean_q = nanoplot.get("mean_read_quality", 0)
        if not mean_q:
            qc = get_qc_stats(main_dir)
            mean_q = qc.get("mean_quality", 0) or qc.get("q_score", 0)
    except Exception as exc:
        logger.error("Dashboard: reading the mean read quality failed: %s",
                     exc)
        return _no_level("error")
    if mean_q and mean_q > 0:
        level = mean_q_level(mean_q)
        return QualityCard(level=level, label=QUALITY_LEVEL_LABELS[level],
                           mean_q=float(mean_q),
                           mean_q_text=f"Q{mean_q:.1f}")
    if nanoplot.get("source", "none") != "none" \
            and not nanoplot.get("number_of_reads"):
        return _no_level("no_reads")
    return _no_level("pending")


def waiting_sentence(*, running: bool, run_started_at: Optional[float],
                     now: float, main_dir: Optional[str] = None,
                     first_batch: Optional[bool] = None) -> Optional[str]:
    """The waiting banner's rule: the sentence while ``running``, before
    the first batch and within ``WAITING_MAX_S`` of the start (no cut-off
    when the start is unknown); None otherwise. ``first_batch`` is the
    caller's answer when it has one (Dash's fingerprint Store carries
    it); otherwise the folder is walked (``first_batch_seen``), and only
    when the other conditions hold."""
    if not running:
        return None
    if run_started_at is not None and int(now - run_started_at) >= WAITING_MAX_S:
        return None
    if first_batch is None:
        first_batch = bool(main_dir) and first_batch_seen(main_dir)
    if first_batch:
        return None
    return WAITING_SENTENCE


def waiting_until(sentence: Optional[str],
                  run_started_at: Optional[float]) -> Optional[float]:
    """When ``sentence`` stops being shown: the cut-off of
    ``waiting_sentence``; None without a sentence or a start."""
    if sentence is None or run_started_at is None:
        return None
    return float(run_started_at) + WAITING_MAX_S


def waiting_elapsed_label(seconds: float) -> str:
    """The waiting banner's time since the start, "1m 05s" (whole
    seconds, truncated; a negative time reads 0m 00s)."""
    minutes, secs = divmod(max(0, int(seconds)), 60)
    return f"{minutes}m {secs:02d}s"


def _sample_label(sample: Optional[str]) -> str:
    return ALL_SAMPLES if sample is None or sample == ALL_SAMPLES else str(sample)


def _state_of_empty(main_dir: str, label: str,
                    has_output: bool) -> Tuple[str, str]:
    """(state, message) of a load that answered no rows."""
    if not has_output and not sample_has_report_file(main_dir, label):
        return "no_output", NO_OUTPUT_MESSAGE
    if label == ALL_SAMPLES:
        return "not_measured", NOT_MEASURED_ANY_MESSAGE
    return "not_measured", NOT_MEASURED_MESSAGE


def gather_dashboard(*, config: Optional[Mapping[str, Any]],
                     sample: Optional[str], main_dir: Optional[str],
                     running: bool, run_started_at: Optional[float],
                     has_output: bool = True,
                     data_changed_at: Optional[float] = None,
                     with_quality: bool = True) -> DashboardView:
    """Load the report of ``sample`` (None or "All Samples": the aggregate)
    and build the view. Never raises: a failed load is the ``error`` state.

    ``main_dir`` is the caller's resolved results folder (empty: there is
    none); only None makes this resolve one from ``config``. ``running`` and
    ``run_started_at`` (epoch seconds) describe the run, ``has_output`` the
    sample, as the caller's lists hold them; ``data_changed_at`` is the
    caller's time at which it last saw the results change (at first, when
    this server first observed them), carried as it is (no file is read
    for it). ``with_quality`` False leaves the Sample Quality card
    uncomputed (``quality`` is its pending card), for a caller that renders
    the counts only: Dash's two tiles, whose callback has its own quality
    card. No cache of its own.
    """
    label = _sample_label(sample)
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config or {})
    sentence = waiting_sentence(running=running,
                                run_started_at=run_started_at,
                                now=time.time(), main_dir=main_dir)
    common = dict(sample=label, waiting=sentence,
                  waiting_until=waiting_until(sentence, run_started_at))
    if not main_dir or not os.path.isdir(main_dir):
        return DashboardView(
            state="no_results", title=NO_DATA_TITLE,
            message=NO_RESULTS_MESSAGE, sequences_analysed=None,
            organisms_found=None, quality=_no_level("pending"),
            data_changed_at=None, **common)
    common.update(quality=(gather_quality(main_dir) if with_quality
                           else _no_level("pending")),
                  data_changed_at=data_changed_at)
    try:
        frame = load_kraken_data(main_dir, label)
        if frame.empty:
            state, message = _state_of_empty(main_dir, label, has_output)
            return DashboardView(
                state=state, title=NO_DATA_TITLE, message=message,
                sequences_analysed=None, organisms_found=None, **common)
        classified, unclassified, _rate = get_classification_stats(frame)
        organisms = count_organisms_found(frame)
    except Exception as exc:
        logger.error("Dashboard: loading %s failed: %s", label, exc,
                     exc_info=True)
        return DashboardView(
            state="error", title=ERROR_TITLE,
            message=str(exc) or type(exc).__name__,
            sequences_analysed=None, organisms_found=None, **common)
    return DashboardView(
        state="ok", title="", message="",
        sequences_analysed=int(classified + unclassified),
        organisms_found=int(organisms), **common)


def _row(info: SampleInfo, m: Optional[SampleMeasures],
         has_output: bool) -> SampleTableRow:
    """One row; ``m`` None is the sample's Error row."""
    if m is None:
        status = grade = "error"
        measured, bases, n50, rate = False, 0, 0, None
    else:
        status, grade, measured = m.status, m.grade, m.measured
        bases, n50, rate = int(m.total_bases), int(m.n50), m.class_rate
    return SampleTableRow(
        sample=info.name, display_name=info.display_name,
        status=status, status_label=SAMPLE_STATUS_LABELS[status],
        grade=grade, grade_label=SAMPLE_GRADE_LABELS[grade],
        reads=int(m.reads) if measured else None,
        species=int(m.organisms) if measured else None,
        bases=bases if bases > 0 else None,
        bases_text=format_sample_bases(bases),
        n50=n50 if n50 > 0 else None, n50_text=format_sample_n50(n50),
        match_rate=float(rate) if rate is not None else None,
        match_rate_text=format_match_rate(rate),
        negative_control=bool(info.negative_control), has_output=has_output)


def _table_row(main_dir: str, info: SampleInfo) -> SampleTableRow:
    # The caller's lists may predate a report on disk; a sample whose
    # report is on disk, or loads, has output whatever they say, the Error
    # row of a report that cannot be read included.
    has_output = bool(info.has_output) \
        or sample_has_report_file(main_dir, info.name)
    try:
        m = sample_measures(main_dir, info.name)
    except Exception as exc:
        logger.error("Dashboard: the table row of %s failed: %s",
                     info.name, exc)
        return _row(info, None, has_output)
    return _row(info, m, has_output or m.measured)


def build_sample_table(*, config: Optional[Mapping[str, Any]],
                       main_dir: Optional[str],
                       samples: Sequence[SampleInfo]
                       ) -> Tuple[SampleTableRow, ...]:
    """One row per sample of ``samples``, in their order ("All Samples" is
    skipped). ``main_dir`` as in ``gather_dashboard``; without one there are
    no rows. A folder that does not exist gives each listed sample the row
    of a sample not yet read, as Dash does."""
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config or {})
    if not main_dir:
        return ()
    return tuple(_table_row(main_dir, info) for info in samples
                 if info.name != ALL_SAMPLES)


# --------------------------------------------------------------------------- #
# The sample table, once per results folder, epoch and sample list
# --------------------------------------------------------------------------- #

#: Tables kept; a few results folders at most are read at once.
_TABLE_MEMO_MAX = 4
_sample_table_memo: "OrderedDict[tuple, tuple]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its
#: build, so concurrent readers of one key build once.
_table_computing: Dict[tuple, threading.Lock] = {}
_table_lock = threading.Lock()


def gather_sample_table(*, config: Optional[Mapping[str, Any]],
                        main_dir: Optional[str],
                        samples: Sequence[SampleInfo]
                        ) -> Tuple[SampleTableRow, ...]:
    """``build_sample_table``, built once per (results folder realpath,
    loader freshness epoch, sample list).

    The table loads every sample's report and QC figures (about 136 ms at
    96 samples), and every open tab asks for it after each change. The
    epoch (``check_data_freshness``) moves when a watched results folder
    changes, settling files included; the sample list carries each
    sample's ``has_output`` and ``negative_control``, so a declared
    negative control builds again without a new epoch. Epoch 0 (the
    freshness check never ran in this process) bypasses the memo, as the
    loaders' own epoch check does. A table with an Error row is not kept,
    so a failure that clears is read again by the next request. A short
    lock guards the memo and each key has its own lock for its build (as
    ``gather_notices`` does): readers of one key that arrive together build
    once, and a hit never waits behind another key's build. Not in the
    key: the per-sample ``nanoplot/`` folders, which the epoch does not
    watch (as for the general alerts). Treat the rows as read-only.
    """
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config or {})
    samples = tuple(samples)
    epoch = loader_utils._freshness_epoch
    if not main_dir or epoch == 0:
        return build_sample_table(config=config, main_dir=main_dir,
                                  samples=samples)
    key = (os.path.realpath(main_dir), epoch, samples)
    with _table_lock:
        cached = _sample_table_memo.get(key)
        if cached is not None:
            _sample_table_memo.move_to_end(key)
            return cached
        key_lock = _table_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _table_lock:
                cached = _sample_table_memo.get(key)
            if cached is not None:
                return cached
            rows = build_sample_table(config=config, main_dir=main_dir,
                                      samples=samples)
            if all(row.status != "error" for row in rows):
                with _table_lock:
                    _sample_table_memo[key] = rows
                    while len(_sample_table_memo) > _TABLE_MEMO_MAX:
                        _sample_table_memo.popitem(last=False)
            return rows
        finally:
            with _table_lock:
                if _table_computing.get(key) is key_lock:
                    del _table_computing[key]


def clear_sample_table_memo() -> None:
    """Forget every built table (run boundaries, perf cold cells)."""
    with _table_lock:
        _sample_table_memo.clear()


def run_start_seconds(status: Optional[Mapping[str, Any]]) -> Optional[float]:
    """The run's start (epoch seconds) from the backend status's
    ``start_time``, read as ``toggle_waiting_banner`` reads it (a local
    ISO-8601 time); None when it is absent or not a time."""
    return status_time_seconds((status or {}).get("start_time"))


def error_dashboard_view(sample: Optional[str], message: str,
                         data_changed_at: Optional[float] = None
                         ) -> DashboardView:
    """The ``error`` view of a computation that raised before a view was
    built (a caller's guard): nothing is stated as measured."""
    return DashboardView(
        sample=_sample_label(sample), state="error", title=ERROR_TITLE,
        message=message, sequences_analysed=None, organisms_found=None,
        quality=_no_level("error"), waiting=None,
        data_changed_at=data_changed_at)
