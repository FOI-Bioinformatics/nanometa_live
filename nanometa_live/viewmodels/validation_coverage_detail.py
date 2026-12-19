"""The coverage detail of one Genome Coverage result: plots, statistics,
interpretation and caveat, from its PAF (plan 3f Task 3, ruling 1).

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module.

``paf_path_for`` is the one file rule: the run-so-far PAF
(``validation/minimap2/<sample>_taxid<tid>.paf``, then the on-demand
``on_demand_validation/<sample>_<tid>_ondemand.paf``) or, in the
single-batch view, the batch's PAF
(``validation/minimap2/batch/<sample>_taxid<tid>_<batch>.paf``).
``gather_coverage_detail`` reads only the file it names, for the API and for
Dash's plots alike.

``gather_coverage_detail`` parses the PAF in the caller's thread
(``parse_paf_coverage``, one depth value per reference position) and keeps
only the numbers derived from it in ``_detail_memo``: at most about 5,000
smoothed depth points, the cumulative curve, 50 histogram bins, the
statistics and their texts. Never the depth array. The memo is keyed on the
PAF's version (realpath, mtime_ns, size, inode) and the MAPQ filter; the
depth threshold only selects which of the kept points are below it.

The numbers and sentences are Dash's (recorded from
``app/components/coverage_plots.py`` in
``tests/fixtures/validation_coverage_oracle/detail_oracle.json``; Dash now
renders this detail, and the statistics and interpretation are
``validation_coverage_statements``'s),
except: the smoothed depth is a moving mean computed from a cumulative sum
(equal to Dash's ``np.convolve`` up to rounding; the convolution took about
1 s at 5 Mbp), its values are rounded to 3 decimals, and V16 states which
positions the histogram leaves out.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Any, Dict, Optional, Tuple, Union

import numpy as np

from nanometa_live.core.parsers.paf_coverage_parser import (
    MAX_GENOME_SIZE,
    aggregate_contig_coverage,
    clear_malformed_warnings,
    parse_paf_coverage,
    read_paf_coverage,
)
from nanometa_live.viewmodels.validation_coverage_statements import coverage_statements

logger = logging.getLogger(__name__)

STATE_OK = "ok"
STATE_FILTERED = "filtered"
STATE_NO_PAF = "no_paf"
STATE_ERROR = "error"

#: Dash's sentences (dash: app/tabs/validation_tab.py update_coverage_plots).
FILTERED_MESSAGE = ("Alignments exist, but none has MAPQ >= {min_mapq}. Lower the "
                    "confidence filter above (0 shows all alignments).")
#: S-M1 of the final review: nothing in the PAF could be drawn, whatever the
#: filter (Dash said "Alignments exist, but none has MAPQ >= 0" here).
NO_USABLE_ALIGNMENT_MESSAGE = (
    "The coverage file holds no alignment that can be drawn: it is empty, its lines "
    f"are not well-formed PAF alignments, or each reference it names is longer than "
    f"{MAX_GENOME_SIZE:,} bp.")
NO_PAF_MESSAGE = ("No PAF file found for this species/sample. Ensure minimap2 validation "
                  "ran and results are in validation/minimap2/.")
ERROR_PREFIX = "The coverage file could not be read: "
#: The horizon of the single-batch view.
BATCH_HORIZON_NOTE = "Coverage of batch {batch} only, not the run so far."
#: V16: what the histogram leaves out above the 99th percentile.
HISTOGRAM_NOTE = ("Positions deeper than {p99:,}x (the 99th percentile of covered depth) "
                  "are not shown: {above:,} of {covered:,} covered positions.")

#: The query's bounds and defaults (dash: app/layouts/validation_layout.py,
#: the confidence filter 0 to 60 and the depth threshold 1 to 1000).
MIN_MAPQ_DEFAULT, MIN_MAPQ_MAX = 0, 60
DEPTH_DEFAULT, DEPTH_MIN, DEPTH_MAX = 10, 1, 1000

#: Dash's plot words (dash: app/components/coverage_plots.py).
DEPTH_TITLE = "How deeply each part of the genome is covered - {ref}"
DEPTH_X_LABEL = "Position along genome"
DEPTH_X_LABEL_ZOOMED = "Position along genome (zoomed to covered region)"
DEPTH_Y_LABEL = "Number of overlapping sequences"
THRESHOLD_LABEL = "{depth}x threshold"
#: The name of the stretches below the threshold (Dash's legend entry).
BELOW_LABEL = "Below {depth}x"
CUMULATIVE_TITLE = "How much of the genome is covered at each depth"
CUMULATIVE_TITLE_REGION = "How much of the covered region ({covered:,} bp) is at each depth"
CUMULATIVE_X_LABEL = "Minimum number of overlapping sequences"
CUMULATIVE_Y_LABEL = "Genome covered (%)"
CUMULATIVE_Y_LABEL_REGION = "Covered region at depth (%)"
CUMULATIVE_NOTE_REGION = "Whole genome: {breadth:.2f}% covered"
HISTOGRAM_MEAN_LABEL = "Mean (covered): {mean:.1f}x"

_MAX_POINTS = 5000
_HISTOGRAM_BINS = 50

#: The stretches below the threshold marked on the depth plot are bounded
#: (each is one band and one row of the plot's hidden table). Only the
#: points of the drawn x-range count (the amplicon zoom). With more than 50
#: stretches, those less than one 600th of the drawn span apart (about one
#: drawn pixel at the plot's width) are marked as one, and of the result the
#: 50 longest are marked; the sentence states it.
MARKED_STRETCHES_MAX = 50
MARK_GAP_FRACTION = 600
#: The words of the sentence; ``where`` names the zoomed region.
REGION_SHOWN = " in the region shown"
JOINED_NOTE = ("The depth is below {depth}x in {runs:,} stretches{where}; stretches less "
               "than {gap:,} bp apart are marked as one ({marked:,} marked), so a marked "
               "stretch may include positions at or above {depth}x.")
JOINED_CAPPED_NOTE = ("The depth is below {depth}x in {runs:,} stretches{where}; stretches "
                      "less than {gap:,} bp apart are marked as one, so a marked stretch "
                      "may include positions at or above {depth}x; of the {merged:,} "
                      "stretches that gives, the {cap} longest are marked.")
CAPPED_NOTE = ("The depth is below {depth}x in {runs:,} stretches{where}, none less than "
               "{gap:,} bp apart; the {cap} longest are marked.")
#: A series of more than this many points is not listed as table rows.
TABLE_ROWS_MAX = 100
TABLE_NOTE = ("The {n:,} values drawn are not listed; the statistics above summarise "
              "the coverage.")


@dataclass(frozen=True)
class CoverageSeries:
    """One line plot. ``x`` and ``y`` are the drawn points (depth: positions,
    at most about 5,000, smoothed as Dash; cumulative: depths and %).
    ``below`` are the x-ranges of the runs of points under the depth
    threshold (first and last x of each run). ``x_range`` is the amplicon
    zoom, else None. ``note`` is the cumulative curve's whole-genome note for
    concentrated coverage. ``below_label`` names the stretches in ``below``
    ("Below {N}x", Dash's legend entry; empty on the cumulative curve);
    ``below_note`` states how the stretches were joined or capped
    (``marked_stretches``), else None. ``listed`` says whether the points
    are written as rows of the plot's table (not the depth plot's, nor a
    curve of more than ``TABLE_ROWS_MAX`` points); ``table_note`` says why
    they are not."""
    x: Tuple[float, ...]
    y: Tuple[float, ...]
    below: Tuple[Tuple[float, float], ...]
    x_range: Optional[Tuple[float, float]]
    title: str
    x_label: str
    y_label: str
    threshold_label: str
    note: Optional[str] = None
    below_label: str = ""
    below_note: Optional[str] = None
    listed: bool = True
    table_note: Optional[str] = None


@dataclass(frozen=True)
class CoverageStat:
    label: str
    value_text: str
    tooltip: str


@dataclass(frozen=True)
class CoverageDetail:
    """The detail of one result. ``state``: ok | filtered | no_paf | error,
    with ``message`` the sentence of a state other than ok. Without plots
    (any state but ok) the series are None and the tuples empty.
    ``interpretation_level``: good | partial | low | none."""
    state: str
    message: str
    key: str
    species: str
    sample_id: str
    reference_text: str
    applied_min_mapq: int
    applied_depth: int
    depth: Optional[CoverageSeries]
    cumulative: Optional[CoverageSeries]
    histogram_edges: Tuple[float, ...]
    histogram_counts: Tuple[int, ...]
    histogram_labels: Tuple[str, ...]
    histogram_mean: Optional[float]
    histogram_mean_label: str
    histogram_note: Optional[str]
    stats: Tuple[CoverageStat, ...]
    interpretation_level: str
    interpretation_text: str
    caveat: Optional[str]
    horizon_note: Optional[str]


# --------------------------------------------------------------------------- #
# The file rule and the query
# --------------------------------------------------------------------------- #

def plain_file_part(name: Any) -> bool:
    """A file-name part without a separator, other than "." and ".."."""
    text = str(name or "")
    if not text or text in (".", ".."):
        return False
    return os.sep not in text and not (os.altsep and os.altsep in text)


def paf_path_for(main_dir: str, sample: str, taxid: int,
                 batch: Optional[str]) -> Optional[str]:
    """The PAF of ``sample`` and ``taxid`` under ``main_dir``: the first
    regular file of the cumulative PAF and the on-demand PAF, or, with
    ``batch``, the batch's PAF. None when there is none, and when ``sample``
    or ``batch`` holds a path separator or is "." or "..": such a name
    cannot leave the folder the rule names."""
    if not main_dir or not plain_file_part(sample) or (batch and not plain_file_part(batch)):
        return None
    mm2 = os.path.join(main_dir, "validation", "minimap2")
    if batch:
        candidates = [os.path.join(mm2, "batch", f"{sample}_taxid{taxid}_{batch}.paf")]
    else:
        candidates = [
            os.path.join(mm2, f"{sample}_taxid{taxid}.paf"),
            os.path.join(main_dir, "on_demand_validation", f"{sample}_{taxid}_ondemand.paf"),
        ]
    return next((p for p in candidates if os.path.isfile(p)), None)


_INT_TEXT = re.compile(r"[+-]?[0-9]{1,9}")
_ASCII_SPACE = " \t\n\r\x0b\x0c"


def _int_value(value: Any) -> Optional[int]:
    """An integer from one query value: an int, a float whose value is an
    integer (Dash's number input can send 30.0; a Python caller only), or a
    text of an optional sign and at most 9 ASCII digits (the six ASCII
    whitespace characters around it stripped). Anything else, a list (a
    repeated parameter) included, is None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        text = value.strip(_ASCII_SPACE)
        if _INT_TEXT.fullmatch(text):
            return int(text)
    return None


def normalise_coverage_query(raw: Any) -> Tuple[int, int]:
    """(min_mapq, depth) from query parameters; never raises. A value that
    is not one integer takes its default (0 and 10); one outside its range
    takes the nearest bound (0 to 60, 1 to 1000)."""
    raw = raw if isinstance(raw, dict) or hasattr(raw, "get") else {}
    mapq = _int_value(raw.get("min_mapq"))
    depth = _int_value(raw.get("depth"))
    mapq = MIN_MAPQ_DEFAULT if mapq is None else min(max(mapq, 0), MIN_MAPQ_MAX)
    depth = DEPTH_DEFAULT if depth is None else min(max(depth, DEPTH_MIN), DEPTH_MAX)
    return mapq, depth


#: Each number's range, by query parameter name.
COVERAGE_NUMBER_RANGES = {"min_mapq": (0, MIN_MAPQ_MAX), "depth": (DEPTH_MIN, DEPTH_MAX)}


def coverage_number_accepted(name: str, text: Any) -> bool:
    """Whether the browser may apply ``text`` as the number ``name``
    (min_mapq or depth) without a correction: one integer by the query
    grammar of ``_int_value`` (an optional sign and at most 9 ASCII digits,
    the six ASCII whitespace characters around them) within the parameter's
    range. Anything else is refused before Apply; ``normalise_coverage_query``
    would take the default or the nearest bound in its place. The browser's
    copy is frontend/src/validation/coverage.ts, held to
    tests/fixtures/api/rules.coverage_numbers.json."""
    low, high = COVERAGE_NUMBER_RANGES[name]
    value = _int_value(text) if isinstance(text, str) else None
    return value is not None and low <= value <= high


# --------------------------------------------------------------------------- #
# The derived numbers (what the memo keeps)
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class _Derived:
    """The numbers and texts derived from one parse, threshold aside.
    ``state`` is ok or filtered (filtered: only ``message`` is set, the
    sentence of why nothing was kept)."""
    state: str
    message: str = ""
    reference_text: str = ""
    depth: Optional[CoverageSeries] = None
    cumulative: Optional[CoverageSeries] = None
    histogram_edges: Tuple[float, ...] = ()
    histogram_counts: Tuple[int, ...] = ()
    histogram_labels: Tuple[str, ...] = ()
    histogram_mean: Optional[float] = None
    histogram_mean_label: str = ""
    histogram_note: Optional[str] = None
    stats: Tuple[CoverageStat, ...] = ()
    interpretation_level: str = "none"
    interpretation_text: str = ""
    caveat: Optional[str] = None


@dataclass(frozen=True)
class _Failed:
    """A file version the parser could not read, with its message."""
    message: str


def _window(ref_length: int) -> int:
    if ref_length > 500_000:
        return max(1, ref_length // 5000)
    return max(1, ref_length // 1000)


def _depth_points(depth: np.ndarray, ref_length: int) -> Tuple[tuple, tuple]:
    """Dash's smoothed and down-sampled depth: the mean over a window of
    ``_window`` positions centred as ``np.convolve(..., mode="same")``
    (positions outside the reference count as 0), at every ``step``-th
    position, ``step = ceil(n / 5000)`` above 5,000 positions, so at most
    5,000 points (Dash's ``n // 5000`` sent up to 9,999 below 10,000
    positions; S-M4 of the final review)."""
    n = len(depth)
    if n > _MAX_POINTS:
        idx = np.arange(0, n, -(-n // _MAX_POINTS))
    else:
        idx = np.arange(n)
    k = _window(ref_length)
    if k > 1 and n > k:
        csum = np.concatenate(([0], np.cumsum(depth, dtype=np.int64)))
        lo = np.clip(idx - k // 2, 0, n)
        hi = np.clip(idx + (k - 1) // 2 + 1, 0, n)
        y = (csum[hi] - csum[lo]) / k
    else:
        y = depth[idx].astype(float)
    return (tuple(int(v) for v in idx.tolist()),
            tuple(round(v, 3) for v in y.tolist()))


def _zoom(cov) -> Optional[Tuple[int, int]]:
    """The amplicon zoom: a single tight locus of concentrated coverage."""
    single_locus = 0 < cov.covered_span <= cov.ref_length * 0.05
    if not (cov.is_concentrated and single_locus):
        return None
    pad = max(cov.covered_span // 2, 200)
    return (max(0, cov.covered_start - pad), min(cov.ref_length, cov.covered_end + pad))


def _depth_series(cov) -> CoverageSeries:
    x, y = _depth_points(cov.depth_array, cov.ref_length)
    x_range = _zoom(cov)
    return CoverageSeries(
        x=x, y=y, below=(), x_range=x_range, title=DEPTH_TITLE.format(ref=cov.ref_name),
        x_label=DEPTH_X_LABEL_ZOOMED if x_range else DEPTH_X_LABEL, y_label=DEPTH_Y_LABEL,
        threshold_label="", listed=False, table_note=TABLE_NOTE.format(n=len(x)))


def _cumulative_series(cov, covered: np.ndarray) -> CoverageSeries:
    """Dash's cumulative curve: the share at or above each depth from 0 (1
    for concentrated coverage, over the covered region) to the 99th
    percentile of covered depth, at most 500."""
    max_d = min(int(np.percentile(covered, 99)) if covered.any() else 1, 500)
    concentrated = cov.is_concentrated and cov.covered_bp > 0
    if concentrated:
        denominator, thresholds = cov.covered_bp, np.arange(1, max_d + 1)
    else:
        denominator, thresholds = cov.ref_length, np.arange(0, max_d + 1)
    ordered = np.sort(cov.depth_array)
    at_or_above = ordered.size - np.searchsorted(ordered, thresholds, side="left")
    fractions = at_or_above / denominator * 100
    listed = len(thresholds) <= TABLE_ROWS_MAX
    return CoverageSeries(
        listed=listed, table_note=None if listed else TABLE_NOTE.format(n=len(thresholds)),
        x=tuple(int(v) for v in thresholds.tolist()),
        y=tuple(round(v, 4) for v in fractions.tolist()), below=(), x_range=None,
        title=(CUMULATIVE_TITLE_REGION.format(covered=cov.covered_bp) if concentrated
               else CUMULATIVE_TITLE),
        x_label=CUMULATIVE_X_LABEL,
        y_label=CUMULATIVE_Y_LABEL_REGION if concentrated else CUMULATIVE_Y_LABEL,
        threshold_label="",
        note=(CUMULATIVE_NOTE_REGION.format(breadth=cov.breadth * 100) if concentrated
              else None))


def _bin_labels(edges) -> Tuple[str, ...]:
    width = edges[1] - edges[0] if len(edges) > 1 else 1.0
    digits = 0 if width >= 1 else (1 if width >= 0.1 else 2)
    return tuple(f"{a:.{digits}f} to {b:.{digits}f}x" for a, b in zip(edges, edges[1:]))


def _histogram(cov, covered: np.ndarray) -> Dict[str, Any]:
    """Dash's histogram of covered depth (50 bins from 0 to the 99th
    percentile), its covered mean, and V16's note on what lies above."""
    max_d = max(int(np.percentile(covered, 99)), 1)
    counts, edges = np.histogram(covered, bins=np.linspace(0, max_d, _HISTOGRAM_BINS + 1))
    mean = cov.local_mean_depth if cov.covered_bp > 0 else cov.mean_depth
    above = int(np.count_nonzero(covered > max_d))
    edges_t = tuple(float(v) for v in edges.tolist())
    return {
        "histogram_edges": edges_t,
        "histogram_counts": tuple(int(v) for v in counts.tolist()),
        "histogram_labels": _bin_labels(edges_t),
        "histogram_mean": float(mean),
        "histogram_mean_label": HISTOGRAM_MEAN_LABEL.format(mean=mean),
        "histogram_note": (HISTOGRAM_NOTE.format(p99=max_d, above=above,
                                                 covered=int(covered.size))
                           if above else None),
    }


def _statements(cov) -> Dict[str, Any]:
    """The statistics, interpretation and caveat
    (``validation_coverage_statements``, one definition for the API and
    Dash)."""
    said = coverage_statements(cov)
    return {**said, "stats": tuple(CoverageStat(label, value, tip)
                                   for label, value, tip in said["stats"])}


def _derived_of(cov) -> _Derived:
    """The kept numbers and texts of a parsed coverage (``CoverageData``)."""
    covered = cov.depth_array[cov.depth_array > 0]
    if covered.size == 0:  # a reference of length 0 cannot hold an alignment
        covered = cov.depth_array
    return _Derived(
        state=STATE_OK, reference_text=f"{cov.ref_name}, {cov.ref_length:,} bp",
        depth=_depth_series(cov), cumulative=_cumulative_series(cov, covered),
        **_histogram(cov, covered), **_statements(cov))


def _derive(path: str, min_mapq: int) -> _Derived:
    """Parse ``path`` and derive the kept numbers; the arrays are dropped on
    return."""
    parsed = parse_paf_coverage(path, min_mapq=min_mapq)
    if not parsed:
        # Why nothing was kept (S-M1): read again, which allocates no depth
        # array when nothing is kept; memoised with the empty result.
        read = read_paf_coverage(path, min_mapq=min_mapq)
        filtered = read.kept == 0 and read.below_mapq > 0
        return _Derived(state=STATE_FILTERED,
                        message=(FILTERED_MESSAGE.format(min_mapq=min_mapq) if filtered
                                 else NO_USABLE_ALIGNMENT_MESSAGE))
    return _derived_of(aggregate_contig_coverage(parsed))


# --------------------------------------------------------------------------- #
# The memo
# --------------------------------------------------------------------------- #

_DETAIL_MEMO_MAX = 16
#: Derived numbers by (realpath, mtime_ns, size, inode, min_mapq), least
#: recently used first out; a version the parser could not read is kept as
#: its ``_Failed`` under min_mapq None (once per file version).
_detail_memo: "OrderedDict[tuple, Union[_Derived, _Failed]]" = OrderedDict()
#: Locks of the derivations in flight, by key; an entry lives as long as its parse.
_detail_computing: Dict[tuple, threading.Lock] = {}
_detail_lock = threading.Lock()
#: Messages already logged: each is logged once at WARNING.
_logged_messages: "OrderedDict[Tuple[str, str], None]" = OrderedDict()
_LOGGED_MAX = 64


class _Unreadable(Exception):
    """A PAF that vanished (no_paf) or could not be opened (error); not kept."""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state, self.message = state, message


def _version(path: str) -> tuple:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        raise _Unreadable(STATE_NO_PAF, NO_PAF_MESSAGE) from None
    except OSError as exc:
        raise _Unreadable(STATE_ERROR, ERROR_PREFIX + type(exc).__name__ + ".") from None
    return (os.path.realpath(path), st.st_mtime_ns, st.st_size, st.st_ino)


def _check_readable(path: str) -> None:
    try:
        with open(path, "rb") as fh:
            fh.read(1)
    except FileNotFoundError:
        raise _Unreadable(STATE_NO_PAF, NO_PAF_MESSAGE) from None
    except OSError as exc:
        raise _Unreadable(STATE_ERROR, ERROR_PREFIX + type(exc).__name__ + ".") from None


def _log_once(path: Optional[str], message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per (file, message), with the exception's text; the
    traceback at DEBUG."""
    where = os.path.realpath(path) if path else "-"
    line = f"{where}: {message}" + (f" ({exc})" if exc is not None and str(exc) else "")
    logger.debug("Coverage detail %s", line, exc_info=exc)
    with _detail_lock:
        if (where, message) in _logged_messages:
            return
        _logged_messages[(where, message)] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Coverage detail %s", line)


def _cached(version: tuple, min_mapq: int):
    """The kept entry of ``version`` under ``min_mapq`` or its failure; call
    under ``_detail_lock``."""
    for key in (version + (min_mapq,), version + (None,)):
        entry = _detail_memo.get(key)
        if entry is not None:
            _detail_memo.move_to_end(key)
            return entry
    return None


def _keep(path: str, key: tuple, entry: Union[_Derived, _Failed]) -> None:
    """Keep ``entry`` unless the file changed during the parse; the older
    versions of the file are dropped."""
    try:
        unchanged = _version(path) == key[:4]
    except _Unreadable:
        unchanged = False
    if not unchanged:
        return
    with _detail_lock:
        for old in [k for k in _detail_memo if k[0] == key[0] and k[1:4] != key[1:4]]:
            del _detail_memo[old]
        _detail_memo[key] = entry
        while len(_detail_memo) > _DETAIL_MEMO_MAX:
            _detail_memo.popitem(last=False)


def _derived(path: str, min_mapq: int) -> Union[_Derived, _Failed]:
    version = _version(path)
    key = version + (min_mapq,)
    with _detail_lock:
        cached = _cached(version, min_mapq)
        if cached is not None:
            return cached
        key_lock = _detail_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _detail_lock:
                cached = _cached(version, min_mapq)
            if cached is not None:
                return cached
            _check_readable(path)  # a refused open is not kept
            try:
                entry: Union[_Derived, _Failed] = _derive(path, min_mapq)
                _keep(path, key, entry)
            except Exception as exc:  # the parser read this version and failed
                entry = _Failed(ERROR_PREFIX + type(exc).__name__ + ".")
                _log_once(path, entry.message, exc)
                _keep(path, version + (None,), entry)
            return entry
        finally:
            with _detail_lock:
                if _detail_computing.get(key) is key_lock:
                    del _detail_computing[key]


def clear_coverage_detail_memo() -> None:
    """Forget every kept derivation and the warnings given (run boundaries,
    perf cold cells)."""
    with _detail_lock:
        _detail_memo.clear()
        _logged_messages.clear()
    clear_malformed_warnings()


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def _below(x: Tuple[float, ...], y: Tuple[float, ...],
           depth: int) -> Tuple[Tuple[float, float], ...]:
    """The x-ranges (first and last x) of the runs of points below ``depth``."""
    runs = []
    start = last = None
    for xv, yv in zip(x, y):
        if yv < depth:
            if start is None:
                start = xv
            last = xv
        elif start is not None:
            runs.append((start, last))
            start = None
    if start is not None:
        runs.append((start, last))
    return tuple(runs)


def marked_stretches(x: Tuple[float, ...], y: Tuple[float, ...], depth: int,
                     x_range: Optional[Tuple[float, float]]
                     ) -> Tuple[Tuple[Tuple[float, float], ...], Optional[str]]:
    """The stretches below ``depth`` to mark, and the sentence when they are
    not every run. With ``x_range`` (the amplicon zoom) only its points
    count: runs are clipped to it before they are counted, joined and
    capped. At most ``MARKED_STRETCHES_MAX`` runs are marked as they are.
    Beyond that, runs less than the drawn span (``x_range``, else the
    points' span) divided by ``MARK_GAP_FRACTION`` apart are marked as one,
    and when more than ``MARKED_STRETCHES_MAX`` remain the longest are kept
    (the earlier of equal ones), in order along the genome."""
    where = ""
    if x_range is not None:
        lo, hi = x_range
        shown = [(xv, yv) for xv, yv in zip(x, y) if lo <= xv <= hi]
        x, y = tuple(p[0] for p in shown), tuple(p[1] for p in shown)
        where = REGION_SHOWN
    runs = _below(x, y, depth)
    if len(runs) <= MARKED_STRETCHES_MAX:
        return runs, None
    lo, hi = x_range if x_range is not None else (x[0], x[-1])
    gap = max(1, -(-int(hi - lo) // MARK_GAP_FRACTION))
    merged = [list(runs[0])]
    for start, end in runs[1:]:
        if start - merged[-1][1] < gap:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    joined = tuple((a, b) for a, b in merged)
    words = dict(depth=depth, runs=len(runs), where=where, gap=gap,
                 cap=MARKED_STRETCHES_MAX, merged=len(joined), marked=len(joined))
    if len(joined) <= MARKED_STRETCHES_MAX:
        return joined, JOINED_NOTE.format(**words)
    order = sorted(range(len(joined)), key=lambda i: (-(joined[i][1] - joined[i][0]), i))
    kept = tuple(joined[i] for i in sorted(order[:MARKED_STRETCHES_MAX]))
    note = JOINED_CAPPED_NOTE if len(joined) < len(runs) else CAPPED_NOTE
    return kept, note.format(**words)


def _empty(row, state: str, message: str, min_mapq: int, depth: int,
           horizon: Optional[str]) -> CoverageDetail:
    return CoverageDetail(
        state=state, message=message, key=row.key, species=row.species,
        sample_id=row.sample_id, reference_text=row.reference_accession or "",
        applied_min_mapq=min_mapq, applied_depth=depth, depth=None, cumulative=None,
        histogram_edges=(), histogram_counts=(), histogram_labels=(), histogram_mean=None,
        histogram_mean_label="", histogram_note=None, stats=(), interpretation_level="none",
        interpretation_text="", caveat=None, horizon_note=horizon)


def _detail(row, entry: _Derived, min_mapq: int, depth: int,
            horizon: Optional[str]) -> CoverageDetail:
    below, below_note = marked_stretches(entry.depth.x, entry.depth.y, depth,
                                         entry.depth.x_range)
    series = replace(entry.depth, below=below, below_note=below_note,
                     threshold_label=THRESHOLD_LABEL.format(depth=depth),
                     below_label=BELOW_LABEL.format(depth=depth))
    return CoverageDetail(
        state=STATE_OK, message="", key=row.key, species=row.species,
        sample_id=row.sample_id, reference_text=entry.reference_text,
        applied_min_mapq=min_mapq, applied_depth=depth, depth=series,
        cumulative=entry.cumulative, histogram_edges=entry.histogram_edges,
        histogram_counts=entry.histogram_counts, histogram_labels=entry.histogram_labels,
        histogram_mean=entry.histogram_mean, histogram_mean_label=entry.histogram_mean_label,
        histogram_note=entry.histogram_note, stats=entry.stats,
        interpretation_level=entry.interpretation_level,
        interpretation_text=entry.interpretation_text, caveat=entry.caveat,
        horizon_note=horizon)


def error_detail(*, sample_id: str, message: str, min_mapq: int = MIN_MAPQ_DEFAULT,
                 depth: int = DEPTH_DEFAULT, key: str = "", species: str = "",
                 horizon: Optional[str] = None) -> CoverageDetail:
    """The error state with ``message``, for a caller that has no result
    to name (a Validation view that failed, a detail the response model
    refused)."""
    return CoverageDetail(
        state=STATE_ERROR, message=message, key=key, species=species,
        sample_id=sample_id, reference_text="", applied_min_mapq=min_mapq,
        applied_depth=depth, depth=None, cumulative=None, histogram_edges=(),
        histogram_counts=(), histogram_labels=(), histogram_mean=None,
        histogram_mean_label="", histogram_note=None, stats=(), interpretation_level="none",
        interpretation_text="", caveat=None, horizon_note=horizon)


@dataclass(frozen=True)
class CoverageTarget:
    """What a detail names when the caller holds no Validation row: the
    result's sample and taxid (Dash's selector names a result so)."""
    sample_id: str
    taxid: int
    species: str = ""
    reference_accession: str = ""

    @property
    def key(self) -> str:
        return f"{self.sample_id}|{self.taxid}|minimap2"


def coverage_detail_of(coverage, *, depth: int = DEPTH_DEFAULT,
                       min_mapq: int = MIN_MAPQ_DEFAULT,
                       row: Any = CoverageTarget("", 0)) -> CoverageDetail:
    """The ok detail of a coverage the caller parsed (``CoverageData``),
    neither read from a file nor kept: for scripts and tests that hold a
    coverage. ``depth`` and ``min_mapq`` are stated as applied."""
    min_mapq, depth = normalise_coverage_query({"min_mapq": min_mapq, "depth": depth})
    return _detail(row, _derived_of(coverage), min_mapq, depth, None)


def gather_coverage_detail(*, row, main_dir: str, min_mapq: int, depth: int,
                           batch: Optional[str] = None) -> CoverageDetail:
    """The coverage detail of ``row`` (a coverage-class result of the
    Validation view; its ``species`` names it) under ``main_dir``, with the
    MAPQ filter ``min_mapq`` and the depth threshold ``depth`` (read as
    ``normalise_coverage_query`` reads them: brought into 0 to 60 and 1 to
    1000, a value that is not an integer taking its default). With
    ``batch``, the batch's PAF and a horizon note. Runs in the caller's
    thread and never raises.

    States: ok; filtered (a PAF without an alignment passing the filter,
    Dash's sentence, or with no alignment that can be drawn at any filter,
    ``NO_USABLE_ALIGNMENT_MESSAGE``); no_paf (Dash's sentence);
    error (the exception's type; its text is logged once)."""
    min_mapq, depth = normalise_coverage_query({"min_mapq": min_mapq, "depth": depth})
    horizon = BATCH_HORIZON_NOTE.format(batch=batch) if batch else None
    path = None
    try:
        path = paf_path_for(main_dir, row.sample_id, row.taxid, batch)
        if path is None:
            return _empty(row, STATE_NO_PAF, NO_PAF_MESSAGE, min_mapq, depth, horizon)
        entry = _derived(path, min_mapq)
    except _Unreadable as state:
        if state.state == STATE_ERROR:
            _log_once(path, state.message)
        return _empty(row, state.state, state.message, min_mapq, depth, horizon)
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + type(exc).__name__ + "."
        _log_once(path, message, exc)
        return _empty(row, STATE_ERROR, message, min_mapq, depth, horizon)
    if isinstance(entry, _Failed):
        return _empty(row, STATE_ERROR, entry.message, min_mapq, depth, horizon)
    if entry.state == STATE_FILTERED:
        return _empty(row, STATE_FILTERED, entry.message, min_mapq, depth, horizon)
    return _detail(row, entry, min_mapq, depth, horizon)
