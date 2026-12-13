"""The per-read BLAST view of one Validation result.

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module. ``gather_reads`` states what the per-read
detail of a BLAST-class result shows: three histograms over every read,
binned here (30 bins, as Dash's ``nbinsx=30``; plan 3e ruling 2), the
confidence call, the reference subjects and one page of 50 reads in Dash's
order, best hit per read by bitscore (ruling 3). ``reads_tsv`` is the export:
every read's best hit, not only the rows of the table (correction V4).

The file is the TSV ``blast_tsv_path`` names, the one Dash's detail panel
reads; it is the only validation file a view opens itself. Its parse is kept
per file version in ``_parse_memo`` (see ``gather_reads``).

Correction V3: the confidence call weighs the result's reference coverage
(the PAF-derived ``genome_breadth`` and ``coverage_concentrated``) when it
was measured, and leaves the component out with a stated reason when it was
not. It never uses per-read query coverage, and the amplicon exemption comes
from the measured coverage, not from the QC read-length heuristic.
"""
from __future__ import annotations

import csv
import io
import logging
import math
import os
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple, Union

import numpy as np

from nanometa_live.core.parsers.blast_confidence import classification_confidence
from nanometa_live.core.utils.validation_levels import subsample_clause
from nanometa_live.core.parsers.blast_validation_parser import (
    blast_tsv_path,
    parse_blast_per_read,
)
from nanometa_live.viewmodels.validation import (
    STATE_ERROR as VIEW_STATE_ERROR,
    ValidationRow,
    ValidationView,
)

logger = logging.getLogger(__name__)

STATE_OK = "ok"
STATE_NO_READS = "no_reads"
STATE_ERROR = "error"
PAGE_SIZE = 50
#: The rows Dash's table holds (``parse_blast_per_read``'s default cut).
TABLE_MAX_ROWS = 5000
HISTOGRAM_BINS = 30
#: dash: app/tabs/validation_tab.py update_blast_detail
NO_READS_MESSAGE = "No per-read BLAST data on disk for this organism."
ERROR_PREFIX = "The per-read BLAST file could not be read: "
UNPARSED_REASON = "it could not be parsed as a BLAST table."
#: Reference subjects sent; the rest are stated in one sentence.
SUBJECTS_SHOWN = 20
#: Ruling T4-e: the per-read detail describes the run so far. In the
#: single-batch view it states so, and a result the run-so-far file does
#: not hold yet is stated as such.
RUN_SO_FAR_NOTE = "Per-read detail: run so far, not this batch."
NOT_IN_RUN_SO_FAR_MESSAGE = (
    "The per-read detail reads the run-so-far BLAST file, which does not "
    "hold this result yet.")
#: The text of a value that was not measured.
NOT_MEASURED = "--"
#: VAL-90 (correction V3): what the confidence call weighs, in one sentence
#: for both interfaces (``classification_confidence``).
CONFIDENCE_HELP = (
    "The confidence call is a heuristic, not a statistical interval: it weighs "
    "the reads' mean identity, their agreement on one reference subject, the "
    "share of the reference genome covered when minimap2 measured it, and the "
    "number of reads (fewer than 10 cannot give high).")
#: Appended to a breadth reason taken from the coverage row of the same pair.
BREADTH_SOURCE = "measured by minimap2"
#: The columns of the table and the export, in Dash's order.
COLUMNS: Tuple[str, ...] = ("qseqid", "sseqid", "pident", "length", "bitscore",
                            "evalue", "qcovs")
#: (distribution, title, x-axis label); dash: app/components/blast_detail_plots.py
HISTOGRAMS: Tuple[Tuple[str, str, str], ...] = (
    ("pident", "Per-read identity", "Identity (%)"),
    ("length", "Per-read alignment length", "Alignment length (bp)"),
    ("bitscore", "Per-read bitscore", "Bitscore"),
)


def decimal_text(value: Any) -> str:
    """One decimal, as the parser rounds identity, bitscore and query
    coverage for Dash's grid; "--" when not measured."""
    number = _finite(value)
    return NOT_MEASURED if number is None else f"{number:.1f}"


def evalue_text(value: Any) -> str:
    """The E-value with two significant digits in scientific notation, the
    exponent without leading zeros ("1.0e-50", "2.3e-5", "1.2e+2"); "0" for
    zero; "--" when not measured or not finite. Correction V12 (ruling T9-c
    of plan 3e): Dash's grid writes the number as JavaScript does, so a
    float such as 9.999999999999999e-51 showed sixteen digits."""
    number = _finite(value)
    if number is None:
        return NOT_MEASURED
    if number == 0:
        return "0"
    mantissa, exponent = f"{number:.1e}".split("e")
    power = int(exponent)
    return f"{mantissa}e{'-' if power < 0 else '+'}{abs(power)}"


def read_row_texts(record: Mapping[str, Any]) -> Dict[str, str]:
    """The texts of a per-read row's decimals, as the page shows them."""
    return {"pident_text": decimal_text(record.get("pident")),
            "bitscore_text": decimal_text(record.get("bitscore")),
            "evalue_text": evalue_text(record.get("evalue")),
            "qcovs_text": decimal_text(record.get("qcovs"))}


def subjects_remainder_text(subjects: int, reads: int) -> Optional[str]:
    """The subjects beyond the first ``SUBJECTS_SHOWN``, in one sentence."""
    if subjects <= 0:
        return None
    noun, verb = ("subject", "holds") if subjects == 1 else ("subjects", "hold")
    unit = "read" if reads == 1 else "reads"
    return f"{subjects:,} more {noun} {verb} {reads:,} {unit}."


def sampled_note(returned_rows: int, total_reads: int) -> str:
    """Dash's note under a table that holds only the top reads."""
    return (f"Showing the top {returned_rows:,} reads by bitscore "
            f"of {total_reads:,} total (plots use all reads).")


# --------------------------------------------------------------------------- #
# The dataclasses
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Histogram:
    """Reads per bin over every read: ``len(edges) == len(counts) + 1``.
    30 equal-width bins over the values' range; one bin of width 1 around a
    single distinct value; empty without reads. ``labels`` names each bin
    by its edges (``bin_labels``), one per count."""
    title: str
    x_label: str
    edges: Tuple[float, ...]
    counts: Tuple[int, ...]
    labels: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ReadsPage:
    """``rows[offset:offset + limit]`` of the table. ``total`` is the number
    of rows available for paging (at most ``TABLE_MAX_ROWS``)."""
    offset: int
    limit: int
    total: int
    rows: Tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class ReadsView:
    """The per-read detail of one result. ``state`` is ``ok``, ``no_reads``
    (no file, or an empty one) or ``error`` (``message`` says why).
    ``total_reads`` is the number of reads (best hit per read), which the
    histograms and the confidence cover; ``page.total`` is what the table
    holds. ``top_subjects`` holds the first ``SUBJECTS_SHOWN`` subjects by
    reads; ``subjects_total`` counts them all and ``subjects_remainder``
    states the rest (None when nothing is left out). The confidence fields
    are empty unless ``ok``; ``confidence_level_text`` and
    ``confidence_score_text`` are Dash's words for them
    (``confidence_texts``), and ``confidence_help`` states what the call
    weighs (``CONFIDENCE_HELP``). ``horizon_note`` says that the detail is the
    run so far when it is shown from the single-batch view, else None.
    Treat as read-only: the rows are shared with the memo."""
    state: str
    message: str
    key: str
    species: str
    total_reads: int
    confidence_level: str
    confidence_score: float
    confidence_reasons: Tuple[str, ...]
    histograms: Tuple[Histogram, Histogram, Histogram]
    top_subjects: Tuple[Mapping[str, Any], ...]
    subjects_total: int
    subjects_remainder: Optional[str]
    page: ReadsPage
    sampled_note: Optional[str]
    horizon_note: Optional[str] = None
    confidence_level_text: str = ""
    confidence_score_text: str = ""
    confidence_help: str = CONFIDENCE_HELP


@dataclass(frozen=True)
class _Parsed:
    """What the view keeps of one parse: the table's rows, not the
    per-read distributions (they are binned at parse time)."""
    total_reads: int
    records: Tuple[Mapping[str, Any], ...]
    top_subjects: Tuple[Mapping[str, Any], ...]
    subjects_total: int
    subjects_remainder: Optional[str]
    subject_agreement: float
    mean_identity: Optional[float]
    histograms: Tuple[Histogram, Histogram, Histogram]


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #

def _finite(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _histogram(values: Sequence[Any], title: str, x_label: str) -> Histogram:
    finite = [v for v in (_finite(x) for x in values) if v is not None]
    if not finite:
        return Histogram(title, x_label, (), ())
    low, high = min(finite), max(finite)
    if low == high:
        edges = (low - 0.5, high + 0.5)
        return Histogram(title, x_label, edges, (len(finite),), bin_labels(edges))
    counts, raw = np.histogram(finite, bins=HISTOGRAM_BINS)
    edges = tuple(float(e) for e in raw)
    return Histogram(title, x_label, edges, tuple(int(c) for c in counts),
                     bin_labels(edges))


def bin_labels(edges: Sequence[float]) -> Tuple[str, ...]:
    """Each bin's edges as "low-high", with thousands separators and as many
    decimals as the bin's width needs to tell neighbouring edges apart (one
    more than the width's leading decimal place, at most 3): "400-520" for
    alignment lengths, "90.95-91.25" for identities, "499.5-500.5" for a bin
    of width 1. The bins are of equal width, so the first sets the
    decimals."""
    if len(edges) < 2:
        return ()
    width = edges[1] - edges[0]
    decimals = (min(3, max(0, math.ceil(-math.log10(width)) + 1))
                if width > 0 else 1)
    text = [f"{e:,.{decimals}f}" for e in edges]
    return tuple(f"{a}-{b}" for a, b in zip(text, text[1:]))


def _record(rec: Mapping[str, Any]) -> Dict[str, Any]:
    """One table row with JSON-plain values (a value not read is None)."""
    length = _finite(rec.get("length"))
    return {"qseqid": str(rec.get("qseqid")), "sseqid": str(rec.get("sseqid")),
            "pident": _finite(rec.get("pident")),
            "length": None if length is None else int(length),
            "bitscore": _finite(rec.get("bitscore")),
            "evalue": _finite(rec.get("evalue")),
            "qcovs": _finite(rec.get("qcovs"))}


def _subject(sub: Mapping[str, Any]) -> Dict[str, Any]:
    return {"sseqid": str(sub.get("sseqid")), "reads": int(sub.get("reads") or 0),
            "mean_pident": _finite(sub.get("mean_pident"))}


def _compact(parsed: Mapping[str, Any]) -> _Parsed:
    dist = parsed["distributions"]
    identities = [v for v in (_finite(x) for x in dist["pident"]) if v is not None]
    subjects = parsed["top_subjects"]  # by reads, descending
    rest = subjects[SUBJECTS_SHOWN:]
    return _Parsed(
        total_reads=int(parsed["total_reads"]),
        records=tuple(_record(r) for r in parsed["records"]),
        top_subjects=tuple(_subject(s) for s in subjects[:SUBJECTS_SHOWN]),
        subjects_total=len(subjects),
        subjects_remainder=subjects_remainder_text(
            len(rest), sum(int(s.get("reads") or 0) for s in rest)),
        subject_agreement=float(parsed.get("subject_agreement") or 0.0),
        mean_identity=sum(identities) / len(identities) if identities else None,
        histograms=tuple(_histogram(dist[name], title, x_label)
                         for name, title, x_label in HISTOGRAMS),
    )


class _State(Exception):
    """A file that gives no reads: ``no_reads`` or ``error``, with its message."""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state, self.message = state, message


def _unreadable(exc: OSError) -> _State:
    # The type only: neither str(exc) (the server's path) nor its strerror
    # (whatever text the platform or a caller put there) reaches a response.
    logger.debug("Per-read file not readable: %s", exc)
    return _State(STATE_ERROR, ERROR_PREFIX + type(exc).__name__ + ".")


def _file_key(path) -> tuple:
    """(realpath, mtime_ns, size, inode); raises ``_State`` for a file that
    is absent or empty."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE) from None
    except OSError as exc:
        raise _unreadable(exc) from None
    if st.st_size == 0:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE)
    return (os.path.realpath(path), st.st_mtime_ns, st.st_size, st.st_ino)


def _check_readable(path) -> None:
    """Open the file before the parser does: the parser turns a refused open
    into an empty result, which would read as a file without reads."""
    try:
        with open(path, "rb") as fh:
            fh.read(1)
    except FileNotFoundError:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE) from None
    except OSError as exc:
        raise _unreadable(exc) from None


def _parse(path, row: ValidationRow, max_rows: int) -> Mapping[str, Any]:
    parsed = parse_blast_per_read(path, row.sample_id, row.taxid, max_rows=max_rows)
    if not parsed.get("records"):
        if not os.path.exists(path):
            raise _State(STATE_NO_READS, NO_READS_MESSAGE)
        raise _State(STATE_ERROR, ERROR_PREFIX + UNPARSED_REASON)
    return parsed


# --------------------------------------------------------------------------- #
# The memo
# --------------------------------------------------------------------------- #

_PARSE_MEMO_MAX = 8
#: Parses kept, by (realpath, mtime_ns, size, inode); least recently used
#: first out. A file version the parser could not read is kept as its
#: ``_State``, so the parser runs (and logs) once per version.
_parse_memo: "OrderedDict[tuple, Union[_Parsed, _State]]" = OrderedDict()
#: Locks of the parses in flight, by key; an entry lives as long as its parse.
_parse_computing: Dict[tuple, threading.Lock] = {}
_parse_lock = threading.Lock()
#: Messages already logged: each is logged once at WARNING.
_logged_messages: "OrderedDict[Tuple[str, str], None]" = OrderedDict()
_LOGGED_MAX = 64


def _log_once(path, message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per (file, message), naming the file and, for an
    unexpected failure, the exception's text; the traceback at DEBUG."""
    where = os.path.realpath(path) if path else "-"
    line = f"{where}: {message}" + (f" ({exc})" if exc is not None else "")
    logger.debug("Per-read BLAST %s", line, exc_info=exc)
    with _parse_lock:
        if (where, message) in _logged_messages:
            return
        _logged_messages[(where, message)] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Per-read BLAST %s", line)


def _parsed(path, row: ValidationRow) -> _Parsed:
    key = _file_key(path)
    with _parse_lock:
        cached = _parse_memo.get(key)
        if cached is not None:
            _parse_memo.move_to_end(key)
            return _held(cached)
        key_lock = _parse_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _parse_lock:
                cached = _parse_memo.get(key)
            if cached is not None:
                return _held(cached)
            _check_readable(path)  # a refused open is not kept
            try:
                result: Union[_Parsed, _State] = _compact(_parse(path, row, TABLE_MAX_ROWS))
            except _State as state:
                if state.state != STATE_ERROR:
                    raise
                # The parser read this version and failed: kept, without
                # the traceback, so it is not parsed (and logged) again.
                result = _State(state.state, state.message)
            _keep(path, key, result)
            return _held(result)
        finally:
            with _parse_lock:
                if _parse_computing.get(key) is key_lock:
                    del _parse_computing[key]


def _held(entry: Union[_Parsed, _State]) -> _Parsed:
    if isinstance(entry, _State):  # a fresh exception: the kept one is never raised
        raise _State(entry.state, entry.message)
    return entry


def _keep(path, key: tuple, entry: Union[_Parsed, _State]) -> None:
    """Keep ``entry`` unless the file changed during the parse."""
    try:
        unchanged = _file_key(path) == key
    except _State:
        unchanged = False
    if not unchanged:
        return
    with _parse_lock:
        # An earlier version of this file is never asked for again.
        for old in [k for k in _parse_memo if k[0] == key[0]]:
            del _parse_memo[old]
        _parse_memo[key] = entry
        while len(_parse_memo) > _PARSE_MEMO_MAX:
            _parse_memo.popitem(last=False)


def clear_reads_memo() -> None:
    """Forget every kept parse (run boundaries, perf cold cells)."""
    with _parse_lock:
        _parse_memo.clear()
        _logged_messages.clear()


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def _offset(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def coverage_row_for(rows: Sequence[ValidationRow],
                     row: ValidationRow) -> Optional[ValidationRow]:
    """The coverage row (method minimap2 or both) of ``row``'s sample and
    organism in ``rows`` whose reference coverage was measured, else None."""
    for other in rows:
        if (other is not row and other.method in ("minimap2", "both")
                and other.sample_id == row.sample_id and other.taxid == row.taxid
                and _finite(other.genome_breadth) is not None):
            return other
    return None


_BREADTH_PREFIXES = ("Broad reference coverage (", "Partial reference coverage (",
                     "Narrow reference coverage (")
_CONCENTRATED_PREFIX = "Concentrated (amplicon-like) coverage:"


def _attributed(reason: str) -> str:
    """A breadth reason that names minimap2 as its measurement."""
    if reason.startswith(_BREADTH_PREFIXES) and reason.endswith("%)."):
        return reason[:-2] + f", {BREADTH_SOURCE})."
    if reason.startswith(_CONCENTRATED_PREFIX):
        return (_CONCENTRATED_PREFIX[:-1] + f" ({BREADTH_SOURCE}):"
                + reason[len(_CONCENTRATED_PREFIX):])
    return reason


def _confidence(row: ValidationRow, parsed: _Parsed,
                breadth_from: Optional[ValidationRow]) -> Dict[str, Any]:
    """V3: the row's identity (else the reads' mean, as Dash), the read
    count, the subject agreement and the measured reference coverage: the
    row's own, else that of ``breadth_from`` when it is a coverage row of
    the same sample and organism (T3-d)."""
    identity = row.identity_mean or parsed.mean_identity or 0.0
    source, borrowed = row, False
    if _finite(row.genome_breadth) is None and breadth_from is not None \
            and coverage_row_for((breadth_from,), row) is breadth_from:
        source, borrowed = breadth_from, True
    breadth = _finite(source.genome_breadth)
    confidence = classification_confidence(
        mean_identity=float(identity),
        coverage_breadth=breadth or 0.0,
        subject_agreement=parsed.subject_agreement,
        n_reads=parsed.total_reads,
        is_concentrated=breadth is not None and bool(source.coverage_concentrated),
        breadth_measured=breadth is not None,
    )
    if borrowed:
        confidence["reasons"] = [_attributed(r) for r in confidence["reasons"]]
    return confidence


def confidence_texts(level: str, score: float) -> Tuple[str, str]:
    """The level and the score as Dash's confidence badge writes them
    (dash: app/components/blast_detail_plots.py ``render_confidence``): the
    level in capitals, the score to two decimals; empty without a call."""
    if not level:
        return "", ""
    return level.upper(), f"{score:.2f}"


def _empty_view(row: Optional[ValidationRow], state: str, message: str, offset: int,
                limit: int = PAGE_SIZE) -> ReadsView:
    return ReadsView(
        state=state, message=message, key="" if row is None else row.key,
        species="" if row is None else row.species, total_reads=0,
        confidence_level="", confidence_score=0.0, confidence_reasons=(),
        histograms=tuple(Histogram(title, x_label, (), ()) for _n, title, x_label in HISTOGRAMS),
        top_subjects=(), subjects_total=0, subjects_remainder=None,
        page=ReadsPage(offset, limit, 0, ()), sampled_note=None)


def error_reads(message: str, offset: int = 0) -> ReadsView:
    """The per-read error state with ``message``, for a failure before a
    result was found."""
    return _empty_view(None, STATE_ERROR, message, _offset(offset))


def not_in_run_so_far(row: ValidationRow, offset: Any = 0) -> ReadsView:
    """The detail of ``row`` (a result of the single-batch view) when the
    run-so-far view holds no result of its sample and organism (T4-e)."""
    return _empty_view(row, STATE_NO_READS, NOT_IN_RUN_SO_FAR_MESSAGE,
                       _offset(offset))


def _unexpected(path, exc: BaseException) -> str:
    """The message of an unexpected failure: the exception's type only (its
    text may carry a server path); the text goes to the log."""
    message = ERROR_PREFIX + type(exc).__name__ + "."
    _log_once(path, message, exc)
    return message


def gather_reads(*, row: ValidationRow, main_dir: str, offset: int = 0,
                 breadth_from: Optional[ValidationRow] = None,
                 limit: int = PAGE_SIZE) -> ReadsView:
    """The per-read detail of ``row`` (a BLAST-class result) under ``main_dir``,
    with the page of ``limit`` rows (50; Dash's grid, which pages itself,
    asks for the whole table) from ``offset`` (a negative or unreadable
    offset is 0; one past the table gives an empty page). Never raises.

    The parse (``parse_blast_per_read``, the table cut at 5,000 rows by
    bitscore, Dash's) is kept in ``_parse_memo`` per file version: (realpath,
    mtime_ns, size, inode), at most 8 files, least recently used out first,
    one lock per key, a newer version of a file dropping the older. A version
    the parser could not read is kept as its ``error`` state, so it is parsed
    once. A file rewritten during its parse, an absent or empty file
    (``no_reads``) and one whose open is refused (``error``) are not kept.

    ``breadth_from`` is the coverage row of the same sample and organism
    (``coverage_row_for`` over the view's rows); its measured reference
    coverage is weighed when ``row`` has none of its own, and the reason
    says it was measured by minimap2. The confidence call is made per
    request (it depends on the rows)."""
    offset = _offset(offset)
    path = None
    try:
        if not main_dir:
            return _empty_view(row, STATE_NO_READS, NO_READS_MESSAGE, offset, limit)
        path = blast_tsv_path(main_dir, row.sample_id, row.taxid)
        parsed = _parsed(path, row)
        confidence = _confidence(row, parsed, breadth_from)
    except _State as state:
        if state.state == STATE_ERROR:
            _log_once(path, state.message)
        return _empty_view(row, state.state, state.message, offset, limit)
    except Exception as exc:  # the error state, never an exception
        return _empty_view(row, STATE_ERROR, _unexpected(path, exc), offset, limit)
    returned = len(parsed.records)
    level_text, score_text = confidence_texts(str(confidence["level"]),
                                              float(confidence["score"]))
    return ReadsView(
        state=STATE_OK, message="", key=row.key, species=row.species,
        total_reads=parsed.total_reads,
        confidence_level=str(confidence["level"]),
        confidence_score=float(confidence["score"]),
        confidence_reasons=tuple(confidence["reasons"]),
        histograms=parsed.histograms, top_subjects=parsed.top_subjects,
        subjects_total=parsed.subjects_total,
        subjects_remainder=parsed.subjects_remainder,
        page=ReadsPage(offset, limit, returned,
                       parsed.records[offset:offset + limit]),
        sampled_note=(sampled_note(returned, parsed.total_reads)
                      if parsed.total_reads > returned else None),
        confidence_level_text=level_text, confidence_score_text=score_text,
    )


def state_tsv(state: str, message: str) -> str:
    """A ``state``/``message`` table: the export of a result without reads."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(("state", "message"))
    writer.writerow((state, message))
    return buffer.getvalue()


def reads_tsv(*, row: ValidationRow, main_dir: str) -> str:
    """Every read's best hit, by bitscore, as tab-separated text with a header
    (``COLUMNS``; identity, bitscore and query coverage to one decimal, as
    Dash's export) (V4: Dash's export held only the 5,000 rows of the table).
    A file without reads gives a ``state``/``message`` table saying why.
    The full parse is not kept; a version the parser could not read is
    (shared with ``gather_reads``), so it is not parsed again. Never raises."""
    import pandas as pd
    path = None
    try:
        if not main_dir:
            return state_tsv(STATE_NO_READS, NO_READS_MESSAGE)
        path = blast_tsv_path(main_dir, row.sample_id, row.taxid)
        key = _file_key(path)
        with _parse_lock:
            failed = _parse_memo.get(key)
        if isinstance(failed, _State):
            _held(failed)
        _check_readable(path)
        try:
            parsed = _parse(path, row, sys.maxsize)
        except _State as state:
            if state.state == STATE_ERROR:
                _keep(path, key, _State(state.state, state.message))
            raise
        frame = pd.DataFrame(parsed["records"], columns=list(COLUMNS))
        return frame.to_csv(sep="\t", index=False, lineterminator="\n")
    except _State as state:
        if state.state == STATE_ERROR:
            _log_once(path, state.message)
        return state_tsv(state.state, state.message)
    except Exception as exc:
        return state_tsv(STATE_ERROR, _unexpected(path, exc))


# --------------------------------------------------------------------------- #
# The result a detail reads (ruling T4-e), for the API and Dash
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ReadsTarget:
    """What a per-read detail reads. ``shown`` is the result in the view the
    page shows; ``row`` the run-so-far (cumulative) result of the same
    sample and organism, whose file, identity, breadth and read count the
    detail describes, with its coverage row ``coverage``; ``note`` the
    horizon note of the single-batch view; ``error`` a view's error message
    when no result could be looked up."""
    shown: Optional[ValidationRow]
    row: Optional[ValidationRow]
    coverage: Optional[ValidationRow]
    note: Optional[str]
    error: Optional[str]


def blast_row(view: ValidationView, sample: str, taxid: int) -> Optional[ValidationRow]:
    """The BLAST-class result of ``sample`` and ``taxid`` in ``view``."""
    return next((r for r in view.rows if r.method_class == "blast"
                 and r.sample_id == sample and r.taxid == taxid), None)


def run_so_far_target(view: ValidationView, shown: ValidationRow,
                      cumulative: Callable[[], ValidationView]) -> ReadsTarget:
    """The result the detail of ``shown`` (a BLAST-class result of ``view``)
    reads. The detail always describes the run so far (ruling T4-e): from
    the single-batch view it reads the result of the same sample and
    organism in the cumulative view (``cumulative()``), which may not exist
    yet, and carries ``RUN_SO_FAR_NOTE``. A cumulative view in its error
    state gives no result."""
    if view.batch.mode != "batch":
        return ReadsTarget(shown, shown, coverage_row_for(view.rows, shown), None, None)
    run = cumulative()
    if run.state == VIEW_STATE_ERROR:
        return ReadsTarget(shown, None, None, RUN_SO_FAR_NOTE, run.message)
    row = blast_row(run, shown.sample_id, shown.taxid)
    coverage = None if row is None else coverage_row_for(run.rows, row)
    return ReadsTarget(shown, row, coverage, RUN_SO_FAR_NOTE, None)


def subsample_note(row: Optional[ValidationRow]) -> Optional[str]:
    """The sentence that says the hit table holds a random subsample's
    reads only (nanometanf's ``blast_max_reads``), or None."""
    if row is None or row.total_reads is None:
        return None
    available = row.store.get("reads_available") if row.store else None
    if not subsample_clause(available, row.total_reads):
        return None
    return (f"BLAST checked a random subsample of {row.total_reads:,} of the "
            f"{int(available):,} reads; the reads and figures below are of "
            "the subsample.")


def target_reads(target: ReadsTarget, main_dir: str, offset: Any = 0,
                 limit: int = PAGE_SIZE) -> ReadsView:
    """The per-read detail of ``target``, with its horizon note and, for a
    check of a random subsample, the sentence that says so."""
    if target.error is not None:
        reads = error_reads(target.error)
    elif target.row is None:
        reads = not_in_run_so_far(target.shown, offset)
    else:
        reads = gather_reads(row=target.row, main_dir=main_dir, offset=offset,
                             breadth_from=target.coverage, limit=limit)
    notes = [n for n in (target.note, subsample_note(target.row)) if n]
    return replace(reads, horizon_note=" ".join(notes) or None)


def target_tsv(target: ReadsTarget, main_dir: str) -> str:
    """The per-read export of ``target`` (``reads_tsv``), or a
    ``state``/``message`` table saying why there is none."""
    if target.error is not None:
        return state_tsv(STATE_ERROR, target.error)
    if target.row is None:
        return state_tsv(STATE_NO_READS, NOT_IN_RUN_SO_FAR_MESSAGE)
    return reads_tsv(row=target.row, main_dir=main_dir)
