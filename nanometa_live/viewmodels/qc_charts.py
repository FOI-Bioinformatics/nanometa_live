"""The Quality Control tab's four processing charts as a view.

The charts are cumulative sequences and cumulative base pairs against the
samples' file times, and sequences and base pairs per sample. The view
holds their series: one point and one bar per sample, in time order. Dash
(Task 10) builds its plotly figures from it and ``GET /qc/charts`` sends
it; the React page draws it.

The source chain is that of today's ``update_qc_plots``
(``app/tabs/qc_tab.py``): fastp's reports (``load_fastp_per_sample``),
else SeqKit's statistics (``seqkit_plot_rows``), else the Kraken2 reports.
The charts cover all samples whatever sample is selected, as in Dash, which
takes the selection as an input and does not use it.

Three corrections apply:

- C1: with only Kraken2 reports, Dash computes base pairs as reads times
  1500 and draws them as "Base Pairs". A Kraken2 report counts reads, not
  bases, so the bases are not measured (None) and ``bases_note`` says why.
  The same holds for SeqKit statistics without a total length, where Dash
  draws 0. A bases value that was not measured is None, never 0.
  Likewise a time: a sample without a file time has a bar and no point
  over time, where Dash's SeqKit helper places it at the request time.
- C5: Dash reads the Kraken2 report files with ``pd.read_csv``, outside the
  loaders' stability window and caches. The view loads each sample of
  ``get_available_samples`` through ``load_kraken_data`` (a report still
  being written is not read) and totals its reads with
  ``get_classification_stats`` (root plus unclassified). The time of a
  sample is its newest Kraken2 output (``freshness_map_for_fingerprint``).
- C6: a caption decided here names the source and states that the charts
  cover all samples and that the charts over time have one point per
  sample, at the time that sample's file was last written.

``gather_qc_charts`` holds the one cache of this module: the charts built
once per (results folder realpath, loader freshness epoch), cleared by
both reset paths (``clear_qc_charts_memo``).
"""
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from nanometa_live.app.tabs.qc_tab_helpers import seqkit_plot_rows
from nanometa_live.app.utils.callback_helpers import get_classification_stats
from nanometa_live.app.utils.freshness import freshness_map_for_fingerprint
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.qc_loaders import (
    load_fastp_per_sample,
    load_seqkit_stats,
)
from nanometa_live.core.utils.sample_detector import get_available_samples
from nanometa_live.core.utils.sample_labels import display_sample_name

logger = logging.getLogger(__name__)

SOURCE_FASTP, SOURCE_SEQKIT, SOURCE_KRAKEN2, SOURCE_NONE = (
    "fastp", "seqkit", "kraken2", "none")
SOURCE_LABELS = {SOURCE_FASTP: "fastp", SOURCE_SEQKIT: "SeqKit",
                 SOURCE_KRAKEN2: "Kraken2"}

#: The titles of Dash's four rendered figures, in its output order.
CHART_TITLES: Tuple[str, str, str, str] = (
    "Cumulative Processed Sequences",
    "Cumulative Processed Base Pairs",
    "Sequences per Sample",
    "Processed Base Pairs per Sample",
)

#: How a point's time is printed, as Dash prints the x values.
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

STATE_OK, STATE_NO_RESULTS, STATE_EMPTY, STATE_ERROR = (
    "ok", "no_results", "empty", "error")
NO_RESULTS_MESSAGE = "Start an analysis to view the processing charts."
#: Dash's empty-state annotation, without its line break.
EMPTY_MESSAGE = (
    "No processed data available. "
    "Plots will appear once fastp, seqkit, or Kraken2 outputs land in the "
    "results directory.")
ERROR_PREFIX = "The processing charts could not be read: "

#: What each source counts, and the file whose time places a sample.
_MEASURES = {
    SOURCE_FASTP: ("the reads and base pairs that passed fastp's filter",
                   "fastp report"),
    SOURCE_SEQKIT: ("the reads and base pairs in SeqKit's statistics",
                    "SeqKit statistics"),
    SOURCE_KRAKEN2: ("the reads Kraken2 counted (classified plus "
                     "unclassified)", "newest Kraken2 output"),
}
BASES_NOTE_KRAKEN2 = (
    "Base pairs were not measured: only Kraken2 reports were found, and a "
    "Kraken2 report counts reads, not bases.")
BASES_NOTE_SEQKIT = (
    "Base pairs were not measured: the SeqKit statistics hold no total "
    "length.")


@dataclass(frozen=True)
class QcPoint:
    """One sample on the charts over time: placed at ``at`` (its file time,
    seconds since the epoch; ``at_text`` in local time, as Dash prints it),
    with the reads and bases of it and every sample before it. The bases
    are None when not measured."""
    sample: str
    at: float
    at_text: str
    cumul_reads: int
    cumul_bases: Optional[int]


@dataclass(frozen=True)
class QcBar:
    """One sample on the per-sample charts; ``bases`` None when not
    measured."""
    sample: str
    display_name: str
    reads: int
    bases: Optional[int]


@dataclass(frozen=True)
class QcCharts:
    """The four charts' series. ``state`` is ``ok``, ``no_results`` (no
    results folder), ``empty`` (no processed data yet) or ``error``;
    ``message`` says why there are no series. ``source`` is ``fastp``,
    ``seqkit``, ``kraken2`` or ``none``; ``caption`` (C6) is empty when
    nothing is drawn; ``bases_note`` (C1) says why the base pairs were not
    measured, None when they were."""
    state: str
    message: str
    source: str
    caption: str
    bases_note: Optional[str]
    points: Tuple[QcPoint, ...]
    bars: Tuple[QcBar, ...]


@dataclass(frozen=True)
class _Sample:
    sample: str
    at: Optional[float]
    reads: int
    bases: Optional[int]


def _fastp_samples(main_dir: str) -> List[_Sample]:
    return [_Sample(row["sample"], float(row["mtime"]),
                    int(row["reads_after"]), int(row["bases_after"]))
            for row in load_fastp_per_sample(main_dir)]


def _seqkit_file_time(seqkit_dir: str, sample: str) -> Optional[float]:
    """A SeqKit sample's file time, from the candidates ``seqkit_plot_rows``
    dates by: its flat TSV, else its ``batch_stats`` folder. None when
    neither exists; the helper then uses the current time, which is not a
    file time (and the memo would keep it for the whole epoch)."""
    for candidate in (os.path.join(seqkit_dir, f"{sample}.tsv"),
                      os.path.join(seqkit_dir, sample, "batch_stats")):
        try:
            return os.stat(candidate).st_mtime
        except OSError:
            continue
    return None


def _seqkit_samples(main_dir: str) -> Tuple[List[_Sample], bool]:
    """SeqKit's rows and whether they carry a total length (``sum_len``);
    without it the bases are not measured, where Dash draws 0. A sample
    without a file time has no point (``_series``)."""
    seqkit_dir = os.path.join(main_dir, "seqkit")
    frame = load_seqkit_stats(main_dir)
    if frame.empty or "num_seqs" not in frame.columns:
        return [], True
    has_bases = "sum_len" in frame.columns
    rows = []
    for row in seqkit_plot_rows(frame, seqkit_dir):
        # The file's own time, read once here: the row's time may be the
        # helper's request-time fallback if the file appeared in between.
        rows.append(_Sample(row["Sample"],
                            _seqkit_file_time(seqkit_dir, row["Sample"]),
                            int(row["Reads"]),
                            int(row["Bp"]) if has_bases else None))
    return rows, has_bases


def _kraken_samples(main_dir: str) -> List[_Sample]:
    """Each sample's reads from its own load (C5); bases not measured (C1).

    The freshness map is computed without a fingerprint: this build is
    itself memoised per epoch, so the map is built once per build.
    """
    samples = [s for s in get_available_samples(main_dir) if s != "All Samples"]
    times = freshness_map_for_fingerprint(main_dir, samples, None)
    out = []
    for sample in samples:
        frame = load_kraken_data(main_dir, sample)
        if frame is None or frame.empty:
            continue
        classified, unclassified, _rate = get_classification_stats(frame)
        if classified + unclassified > 0:
            out.append(_Sample(sample, times.get(sample),
                               classified + unclassified, None))
    return out


def _collect(main_dir: str) -> Tuple[str, List[_Sample], Optional[str]]:
    """(source, samples, bases note) by Dash's source chain."""
    if os.path.exists(os.path.join(main_dir, "fastp")):
        rows = _fastp_samples(main_dir)
        if rows:
            return SOURCE_FASTP, rows, None
    if os.path.exists(os.path.join(main_dir, "seqkit")):
        rows, has_bases = _seqkit_samples(main_dir)
        if rows:
            return (SOURCE_SEQKIT, rows,
                    None if has_bases else BASES_NOTE_SEQKIT)
    if os.path.exists(os.path.join(main_dir, "kraken2")):
        rows = _kraken_samples(main_dir)
        if rows:
            return SOURCE_KRAKEN2, rows, BASES_NOTE_KRAKEN2
    return SOURCE_NONE, [], None


def charts_caption(source: str, untimed: int = 0) -> str:
    """The caption (C6): the source, what it counts, that every sample is
    drawn whatever sample is selected, and what a point over time is."""
    if source not in _MEASURES:
        return ""
    measure, timed_by = _MEASURES[source]
    caption = (
        f"Source: {SOURCE_LABELS[source]}, {measure}. The charts cover all "
        "samples, whatever sample is selected. In the two charts over time "
        f"each point is one sample, placed at the time of its {timed_by}; "
        "they do not show a sample's progress batch by batch.")
    if untimed:
        noun, verb = (("sample has", "appears") if untimed == 1
                      else ("samples have", "appear"))
        caption += (f" {untimed} {noun} no recorded file time and {verb} "
                    "in the per-sample charts only.")
    return caption


def _series(samples: List[_Sample]) -> Tuple[Tuple[QcPoint, ...],
                                             Tuple[QcBar, ...]]:
    """Points and bars in time order (a stable sort; Dash's is not, so
    samples with equal times may be drawn in another order there). A
    sample without a time has a bar and no point."""
    timed = sorted((s for s in samples if s.at is not None),
                   key=lambda s: s.at)
    points, reads, bases = [], 0, 0
    for s in timed:
        reads += s.reads
        bases = None if bases is None or s.bases is None else bases + s.bases
        points.append(QcPoint(
            sample=s.sample, at=s.at,
            at_text=datetime.fromtimestamp(s.at).strftime(TIME_FORMAT),
            cumul_reads=reads, cumul_bases=bases))
    untimed = [s for s in samples if s.at is None]
    bars = tuple(QcBar(sample=s.sample, display_name=display_sample_name(s.sample),
                       reads=s.reads, bases=s.bases)
                 for s in timed + untimed)
    return tuple(points), bars


def build_qc_charts(main_dir: Optional[str]) -> QcCharts:
    """The charts of the results folder ``main_dir``, uncached."""
    if not main_dir or not os.path.isdir(main_dir):
        return QcCharts(state=STATE_NO_RESULTS, message=NO_RESULTS_MESSAGE,
                        source=SOURCE_NONE, caption="", bases_note=None,
                        points=(), bars=())
    try:
        source, samples, bases_note = _collect(main_dir)
        points, bars = _series(samples)
    except Exception as exc:
        # The routes log once per message (plan 3b rule).
        logger.debug("QC charts: reading %s failed", main_dir, exc_info=True)
        return QcCharts(state=STATE_ERROR,
                        message=ERROR_PREFIX + (str(exc) or type(exc).__name__),
                        source=SOURCE_NONE, caption="", bases_note=None,
                        points=(), bars=())
    if not samples:
        return QcCharts(state=STATE_EMPTY, message=EMPTY_MESSAGE,
                        source=SOURCE_NONE, caption="", bases_note=None,
                        points=(), bars=())
    return QcCharts(state=STATE_OK, message="", source=source,
                    caption=charts_caption(source, len(bars) - len(points)),
                    bases_note=bases_note, points=points, bars=bars)


# --------------------------------------------------------------------------- #
# The charts, once per results folder and epoch
# --------------------------------------------------------------------------- #

#: Chart sets kept; a few results folders at most are read at once.
_CHARTS_MEMO_MAX = 4
_charts_memo: "OrderedDict[tuple, QcCharts]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its
#: build, so concurrent readers of one key build once.
_charts_computing: Dict[tuple, threading.Lock] = {}
_charts_lock = threading.Lock()


def _memoised(key: tuple, main_dir: str) -> QcCharts:
    with _charts_lock:
        cached = _charts_memo.get(key)
        if cached is not None:
            _charts_memo.move_to_end(key)
            return cached
        key_lock = _charts_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _charts_lock:
                cached = _charts_memo.get(key)
            if cached is not None:
                return cached
            charts = build_qc_charts(main_dir)
            if charts.state != STATE_ERROR:
                with _charts_lock:
                    _charts_memo[key] = charts
                    while len(_charts_memo) > _CHARTS_MEMO_MAX:
                        _charts_memo.popitem(last=False)
            return charts
        finally:
            with _charts_lock:
                if _charts_computing.get(key) is key_lock:
                    del _charts_computing[key]


def gather_qc_charts(*, config: Optional[Mapping[str, Any]],
                     main_dir: Optional[str]) -> QcCharts:
    """``build_qc_charts`` once per (results folder realpath, loader
    freshness epoch).

    ``main_dir`` None resolves the folder from ``config`` as the Dash tab
    does; nothing else of the configuration changes the charts, and no
    sample is taken (C6). The epoch (``check_data_freshness``) moves when a
    watched results folder changes, fastp/, seqkit/ and kraken2/ among
    them, and when a report there leaves its stability window. Epoch 0
    (the freshness check never ran in this process) bypasses the memo, as
    the loaders' own epoch check does. A chart set in the error state is
    not kept. A short lock guards the memo and each key has its own lock
    for its build (as ``gather_qc_table``): readers of one key that arrive
    together build once, and a hit never waits behind another key's
    build. Treat the charts as read-only.
    """
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config or {})
    epoch = loader_utils._freshness_epoch
    if not main_dir or not os.path.isdir(main_dir) or epoch == 0:
        return build_qc_charts(main_dir)
    return _memoised((os.path.realpath(main_dir), epoch), main_dir)


def clear_qc_charts_memo() -> None:
    """Forget every built chart set (run boundaries, perf cold cells)."""
    with _charts_lock:
        _charts_memo.clear()
